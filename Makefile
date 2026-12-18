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

# not in CI
.PHONY: train-text train-image train-fusion register-bundle evaluate-bundle bundle-demo
TRAINING = PYTHONPATH=src $(VENV_BIN)/python -m ml_lifecycle.infrastructure.training
BASE ?= distilbert-base-uncased
EPOCHS ?= 3
BATCH_SIZE ?= 32
MAX_LENGTH ?= 128
SEED ?= 42
DEVICE ?= auto
LR ?= 5e-5
PATIENCE ?= 2
CLASS_WEIGHT ?= balanced
OBJECTIVE ?= f1
EXPERIMENT ?= artifacts/t81
LEGACY ?= artifacts/bundles/bundle-2026-12-18-b
TEXT_FLAGS = --dataset "$(or $(DATASET),data/civil_comments_50k.parquet)" --seed $(SEED)
TRAIN_FLAGS = --base "$(BASE)" --epochs $(EPOCHS) --batch-size $(BATCH_SIZE) --max-length $(MAX_LENGTH) \
	--device $(DEVICE) --learning-rate $(LR) --class-weight $(CLASS_WEIGHT) --patience $(PATIENCE) \
	--objective $(OBJECTIVE) $(if $(WEIGHT_CAP),--weight-cap $(WEIGHT_CAP))

.PHONY: text-diagnostics text-baseline text-transformer text-test text-legacy text-benchmark
text-diagnostics:
	$(TRAINING).text_data $(TEXT_FLAGS) --out "$(EXPERIMENT)"

text-baseline:
	$(TRAINING).train_baseline $(TEXT_FLAGS) --out "$(EXPERIMENT)" --objective $(OBJECTIVE) --plots

text-transformer: BASE = artifacts/pretrained/bert
text-transformer: EPOCHS = 1
text-transformer: BATCH_SIZE = 64
text-transformer: MAX_LENGTH = 64
text-transformer: LR = 0.0001
text-transformer:
	$(TRAINING).train_text $(TEXT_FLAGS) $(TRAIN_FLAGS) --split-dir "$(EXPERIMENT)" --out "$(EXPERIMENT)/bert" --plots

text-test:
	$(TRAINING).evaluate_bundle $(TEXT_FLAGS) --out "$(EXPERIMENT)" --bundle "$(EXPERIMENT)/bert" --mode test --plots

text-legacy:
	$(TRAINING).evaluate_bundle $(TEXT_FLAGS) --out "$(EXPERIMENT)" --bundle "$(LEGACY)" --mode legacy-validation --objective $(OBJECTIVE) --plots

text-benchmark:
	mkdir -p "$(EXPERIMENT)"
	$(VENV_BIN)/python scripts/benchmark_inference.py --bundle "$(LEGACY)" > "$(EXPERIMENT)/cold.json"
	$(VENV_BIN)/python scripts/benchmark_inference.py --bundle "$(LEGACY)" --warmup > "$(EXPERIMENT)/warm.json"
	cat "$(EXPERIMENT)/cold.json" "$(EXPERIMENT)/warm.json"


.PHONY: require-bundle
train-text train-image train-fusion register-bundle evaluate-bundle: require-bundle
require-bundle:
	@test -n "$(BUNDLE)" || { echo "Set BUNDLE=artifacts/bundles/bundle-YYYY-MM-DD-a"; exit 1; }

train-text:
	$(TRAINING).train_text $(TEXT_FLAGS) $(TRAIN_FLAGS) --out "$(BUNDLE)"

train-image:
	$(TRAINING).train_image --out "$(BUNDLE)" $(if $(EVAL_CSV),--eval-csv "$(EVAL_CSV)") $(if $(CLIP_MODEL),--model "$(CLIP_MODEL)")

train-fusion:
	$(TRAINING).train_fusion --bundle "$(BUNDLE)" $(if $(DATASET),--dataset "$(DATASET)")

register-bundle:
	$(TRAINING).register_bundle --bundle "$(BUNDLE)" --stage CANDIDATE

evaluate-bundle:
	$(TRAINING).evaluate_bundle --bundle "$(BUNDLE)" --dataset "$(DATASET)"

bundle-demo:
	@set -eu; \
	export DATABASE_URL="$${DATABASE_URL:-sqlite:///artifacts/registry.sqlite}"; \
	mkdir -p artifacts/bundles; \
	for letter in a b c d e f g h i j k l m n o p q r s t u v w x y z; do \
		dir="artifacts/bundles/bundle-$$(date -u +%F)-$$letter"; \
		if mkdir "$$dir" 2>/dev/null; then \
			$(MAKE) -j1 train-image train-fusion register-bundle BUNDLE="$$dir" DATASET= EVAL_CSV=; \
			exit 0; \
		fi; \
	done; echo "Cannot create another bundle for today" >&2; exit 1

# Defense stack uses its own Compose project, credentials, volumes and ML registry.
DEMO = docker compose -p post-checker-demo --env-file .env.demo.local -f docker-compose.demo.yml
FRONTEND_PORT ?= 8501
export FRONTEND_PORT

.PHONY: frontend frontend-install demo-stub demo-real demo-down demo-logs export-experiments

frontend-install:
	$(PYTHON) -m venv frontend/.venv
	frontend/.venv/bin/python -m pip install -r frontend/requirements.txt

frontend:
	@test -x frontend/.venv/bin/streamlit || $(MAKE) frontend-install
	cd frontend && .venv/bin/python -m streamlit run app.py --server.address=127.0.0.1 --server.port=$(FRONTEND_PORT)

demo-real demo-stub:
	$(PYTHON) scripts/demo_env.py $(if $(filter demo-real,$@),--real)
	$(DEMO) $(if $(filter demo-real,$@),-f docker-compose.real.yml) up --build --wait --wait-timeout 300
	$(if $(filter demo-real,$@),$(DEMO) -f docker-compose.real.yml exec -T moderation-api python - < scripts/demo_probe.py)
	@echo "Post Checker is ready at http://localhost:$(FRONTEND_PORT)"

demo-down:
	$(DEMO) --profile monitoring down

.PHONY: monitor
monitor:
	$(DEMO) --profile monitoring up -d --no-deps prometheus

demo-logs:
	$(DEMO) logs --tail=80 -f

export-experiments:
	$(PYTHON) scripts/export_experiments.py

# Acceptance tests use random loopback ports and a disposable Compose project.
.PHONY: e2e e2e-real

e2e e2e-real: export-openapi
	$(VENV_BIN)/python -m pytest -qs --confcutdir=tests/e2e tests/e2e/acceptance.py $(if $(filter e2e-real,$@),--real)

.PHONY: demo-metrics
demo-metrics:
	@set -eu; . ./.env.demo.local; \
	for port in 8000 8001; do \
		printf 'Authorization: Bearer %s\n' "$$DEMO_USER_KEY" | \
		  curl -fsS -H @- "http://127.0.0.1:$$port/metrics"; \
	done
