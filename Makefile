PYTHON ?= python3
VENV_BIN := .venv/bin

.PHONY: install test lint format export-schemas export-openapi export-feedback drift-check up down config

install:
	$(PYTHON) -m venv .venv
	$(VENV_BIN)/python -m pip install -r requirements-dev.txt
	$(VENV_BIN)/python -m pip install -e .

test:
	$(VENV_BIN)/pytest

lint:
	$(VENV_BIN)/ruff check src tests

format:
	$(VENV_BIN)/ruff format src tests

export-schemas: export PATH := $(abspath $(VENV_BIN)):$(PATH)
export-schemas:
	PYTHONPATH=src python scripts/export_schemas.py

export-openapi:
	$(VENV_BIN)/python scripts/export_openapi.py

export-feedback:
	PYTHONPATH=src $(VENV_BIN)/python -m moderation.infrastructure.export.job

drift-check:
	PYTHONPATH=src $(VENV_BIN)/python -m ml_lifecycle.infrastructure.worker.drift_monitor

up:
	docker compose up --build

down:
	docker compose down

config:
	docker compose config
