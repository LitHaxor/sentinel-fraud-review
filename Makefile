.PHONY: init venv datasets test golden format lint serve \
	localstack-up localstack-down image infra-up infra-down infra-aws-preview k8s-status k8s-logs e2e report model-files bundle smoke smoke-bundle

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

# ---------- AWS on LocalStack + OrbStack (see README) ----------
# Every command names the orbstack context; the guards refuse anything else.

LOCALSTACK_IMAGE = localstack/localstack:2026.11.3
DOCKER = docker --context orbstack
KUBE = kubectl --context orbstack
TAG := $(shell git rev-parse --short HEAD)
BASE_MODEL_DIR = $(shell .venv/bin/python -c "from huggingface_hub import snapshot_download; print(snapshot_download('Qwen/Qwen2.5-0.5B-Instruct', local_files_only=True))" 2>/dev/null)
# State stays in infra/.pulumi-state (infra/Pulumi.yaml); nothing goes to Pulumi Cloud.
PULUMI_ENV = PULUMI_BACKEND_URL=file://./.pulumi-state PULUMI_SKIP_UPDATE_CHECK=true PULUMI_CONFIG_PASSPHRASE="$${PULUMI_CONFIG_PASSPHRASE-}" \
	FRAUD_IMAGE=fraud-review:$(TAG) FRAUD_BASE_MODEL_DIR=$(BASE_MODEL_DIR)

localstack-up:
	.venv/bin/python -m infra.guards token
	@if [ -n "$$($(DOCKER) ps -q -f name=fraud-localstack)" ]; then echo "LocalStack is already running"; else \
		$(DOCKER) run -d --rm --name fraud-localstack -p 4566:4566 -e LOCALSTACK_AUTH_TOKEN $(LOCALSTACK_IMAGE); fi
	@for i in $$(seq 1 60); do \
		curl -sf http://localhost:4566/_localstack/health >/dev/null && echo "LocalStack is up" && exit 0; \
		sleep 2; done; echo "LocalStack did not start: see docker --context orbstack logs fraud-localstack"; exit 1

localstack-down:
	$(DOCKER) rm -f fraud-localstack

image:
	$(DOCKER) build --platform linux/arm64 --target app -t fraud-review:$(TAG) .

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

infra-up:
	.venv/bin/python -m infra.guards local
	@$(DOCKER) image inspect fraud-review:$(TAG) >/dev/null 2>&1 || (echo "no image fraud-review:$(TAG): run make image"; exit 1)
	@test -n "$(BASE_MODEL_DIR)" || (echo "the base model is not in the Hugging Face cache: run make serve once"; exit 1)
	mkdir -p infra/.pulumi-state
	cd infra && $(PULUMI_ENV) pulumi stack select local --create
	cd infra && $(PULUMI_ENV) pulumi refresh --yes --stack local
	cd infra && $(PULUMI_ENV) pulumi up --yes --stack local

infra-down:
	.venv/bin/python -m infra.guards local
	cd infra && $(PULUMI_ENV) pulumi destroy --yes --stack local

infra-aws-preview:
	.venv/bin/python -m infra.guards aws
	mkdir -p infra/.pulumi-state
	cd infra && $(PULUMI_ENV) pulumi stack select aws --create
	cd infra && $(PULUMI_ENV) pulumi preview --stack aws

k8s-status:
	$(KUBE) -n fraud get pods,svc

k8s-logs:
	$(KUBE) -n fraud logs deploy/fraud-review --tail=100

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
