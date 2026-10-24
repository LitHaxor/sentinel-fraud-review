.PHONY: init venv datasets test golden format lint serve

CODE = src apps tests notebooks infra

init: venv datasets

venv:
	uv venv --allow-existing
	uv pip install -r requirements/dev.txt
	uv pip install -e .

datasets: datasets/sparkov/fraudTrain.csv

datasets/sparkov/fraudTrain.csv:
	.venv/bin/kaggle datasets download kartik2112/fraud-detection -p datasets/sparkov --unzip

test:
	.venv/bin/pytest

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
