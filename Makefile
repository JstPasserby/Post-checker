PYTHON ?= python3
VENV_BIN := .venv/bin

.PHONY: install test lint format up down config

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

up:
	docker compose up --build

down:
	docker compose down

config:
	docker compose config
