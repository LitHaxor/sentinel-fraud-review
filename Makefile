.PHONY: init venv datasets test golden format lint serve \
	localstack-up localstack-down image infra-up infra-down infra-aws-preview k8s-status k8s-logs e2e report model-files bundle smoke smoke-bundle up down app-up app-down aws-manifests aws-app-up

CODE = src apps tests notebooks infra e2e scripts

# Local settings and secrets (gitignored); see .env.example.
-include .env
export LOCALSTACK_AUTH_TOKEN PULUMI_CONFIG_PASSPHRASE

init: venv datasets

venv:
	uv venv --allow-existing
	uv pip install -r requirements/dev.txt
	uv pip install -e .

datasets: datasets/sparkov/fraudTrain.csv

datasets/sparkov/fraudTrain.csv:
	.venv/bin/kaggle datasets download kartik2112/fraud-detection -p datasets/sparkov --unzip

# Unit, app and infra tests, with a coverage gate (88%; was 91% when the gate was added).
test:
	.venv/bin/pytest --cov=apps --cov=utils --cov=infra --cov-report=term-missing:skip-covered \
		--cov-report=xml:coverage.xml --cov-fail-under=88

golden:
	.venv/bin/pytest -m golden

format:
	.venv/bin/black $(CODE)
	.venv/bin/ruff check --fix $(CODE)

lint:
	.venv/bin/black --check $(CODE)
	.venv/bin/ruff check $(CODE)

serve:
	.venv/bin/uvicorn apps.main:app --port 8000

# ---------- AWS on LocalStack + OrbStack (see design/infrastructure.md) ----------
# Pulumi sets up the infrastructure (infra/). LocalStack and the app run from the plain
# Kubernetes manifests in k8s/. Every kubectl command names the orbstack context, and the
# guards refuse anything else.

DOCKER = docker --context orbstack
KUBE = kubectl --context orbstack
TAG := $(shell git rev-parse --short HEAD)
AWS_REGION_REAL ?= eu-west-1
BASE_MODEL_DIR = $(shell .venv/bin/python -c "from huggingface_hub import snapshot_download; print(snapshot_download('Qwen/Qwen2.5-0.5B-Instruct', local_files_only=True))" 2>/dev/null)
# State stays in infra/.pulumi-state (infra/Pulumi.yaml); nothing goes to Pulumi Cloud.
PULUMI_ENV = PULUMI_BACKEND_URL=file://./.pulumi-state PULUMI_SKIP_UPDATE_CHECK=true PULUMI_CONFIG_PASSPHRASE="$${PULUMI_CONFIG_PASSPHRASE-}" \
	FRAUD_BASE_MODEL_DIR=$(BASE_MODEL_DIR)

# The app image; also tagged :local, which k8s/local/30-deployment.yaml runs.
image:
	$(DOCKER) build --platform linux/arm64 --target app -t fraud-review:$(TAG) -t fraud-review:local .

# The model packaged as a Docker image: the app with the fine-tuned model baked in.
model-files:
	.venv/bin/python scripts/package_model.py build/model

bundle: model-files
	$(DOCKER) build --platform linux/arm64 --target bundle -t fraud-review-bundle:$(TAG) .

# Start an image, check that it answers (the bundle also scores a transaction), stop it.
smoke:
	DOCKER="$(DOCKER)" scripts/docker_smoke.sh app fraud-review:$(TAG)

smoke-bundle:
	DOCKER="$(DOCKER)" scripts/docker_smoke.sh bundle fraud-review-bundle:$(TAG)

# The whole local fleet, in order: LocalStack, then the infrastructure, then the app.
up: localstack-up infra-up app-up
down: app-down infra-down localstack-down

# 1. LocalStack as a pod (k8s/local/localstack/). Its token becomes a Secret, read from .env.
localstack-up:
	.venv/bin/python -m infra.guards token
	.venv/bin/python -m infra.guards context
	$(KUBE) apply -f k8s/local/localstack/00-namespace.yaml
	@$(KUBE) -n localstack create secret generic localstack-auth \
		--from-literal=LOCALSTACK_AUTH_TOKEN="$$LOCALSTACK_AUTH_TOKEN" --dry-run=client -o yaml | $(KUBE) apply -f -
	$(KUBE) apply -f k8s/local/localstack/
	$(KUBE) -n localstack rollout status deploy/localstack --timeout=300s
	@for i in $$(seq 1 60); do \
		curl -sf http://localhost:4566/_localstack/health >/dev/null && echo "LocalStack is up on localhost:4566" && exit 0; \
		sleep 2; done; echo "LocalStack is not reachable on localhost:4566"; exit 1

# 2. The infrastructure in LocalStack: S3 and the model upload, DynamoDB, Kinesis (Pulumi).
infra-up:
	.venv/bin/python -m infra.guards local
	@test -n "$(BASE_MODEL_DIR)" || (echo "the base model is not in the Hugging Face cache: run make serve once"; exit 1)
	mkdir -p infra/.pulumi-state
	cd infra && $(PULUMI_ENV) pulumi stack select local --create
	cd infra && $(PULUMI_ENV) pulumi refresh --yes --stack local
	cd infra && $(PULUMI_ENV) pulumi up --yes --stack local

# 3. The app (k8s/local/), running the latest `make image` build.
app-up:
	.venv/bin/python -m infra.guards local
	@$(DOCKER) image inspect fraud-review:local >/dev/null 2>&1 || (echo "no image fraud-review:local: run make image"; exit 1)
	$(KUBE) apply -f k8s/local/
	$(KUBE) -n fraud rollout restart deploy/fraud-review
	$(KUBE) -n fraud rollout status deploy/fraud-review --timeout=900s

app-down:
	.venv/bin/python -m infra.guards context
	$(KUBE) delete -f k8s/local/ --ignore-not-found

infra-down:
	.venv/bin/python -m infra.guards local
	cd infra && $(PULUMI_ENV) pulumi destroy --yes --stack local

localstack-down:
	.venv/bin/python -m infra.guards context
	$(KUBE) delete -f k8s/local/localstack/ --ignore-not-found

k8s-status:
	$(KUBE) -n localstack get pods,svc
	$(KUBE) -n fraud get pods,svc,hpa

k8s-logs:
	$(KUBE) -n fraud logs deploy/fraud-review --tail=100

# Real AWS (not deployed yet): preview the infrastructure, then fill k8s/aws/ from its
# outputs into build/k8s/aws (gitignored) and apply that with the cluster's own kubeconfig.
infra-aws-preview:
	.venv/bin/python -m infra.guards aws
	mkdir -p infra/.pulumi-state
	cd infra && $(PULUMI_ENV) pulumi stack select aws --create
	cd infra && $(PULUMI_ENV) pulumi preview --stack aws

aws-manifests:
	.venv/bin/python -m infra.guards aws
	mkdir -p build
	cd infra && $(PULUMI_ENV) pulumi stack output --json --stack aws > ../build/aws-outputs.json
	.venv/bin/python scripts/render_k8s.py build/aws-outputs.json $(TAG) $(AWS_REGION_REAL) build/k8s/aws

aws-app-up: aws-manifests
	.venv/bin/python -m infra.guards aws-k8s
	KUBECONFIG="$$FRAUD_KUBECONFIG" kubectl apply -f build/k8s/aws/

# End-to-end browser check against a running app (make serve, or the pod at :8080).
URL ?= http://localhost:8000
OUT ?= e2e/out
PATIENCE ?= 90
e2e:
	.venv/bin/python e2e/browser_check.py --url $(URL) --out $(OUT) --patience $(PATIENCE)

# The end-to-end report: LaTeX sources in report/ (gitignored), the PDF at the root.
report:
	cd report && tectonic report.tex
	cp report/report.pdf report.pdf
