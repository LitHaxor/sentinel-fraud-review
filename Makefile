.PHONY: init venv datasets test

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
