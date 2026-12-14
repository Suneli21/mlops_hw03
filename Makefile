CONFIG ?= baseline
LOAD_TOKEN ?= $(shell grep -E '^AUTH_TOKENS=' .env | head -1 | cut -d= -f2 | cut -d, -f1 | cut -d: -f1)
SPLIT ?= eval
RUNS ?= 2
CONCURRENCY ?= 4

.PHONY: up down clean health seed reindex test eval load logs

up:
	docker compose build app
	docker compose up -d

down:
	docker compose down

clean:
	docker compose down -v
	rm -rf artifacts/eval_*.jsonl artifacts/eval_*.json artifacts/load_*.json
	@echo "Removed containers, volumes and eval artifacts. Original data/service_state.json is untouched."

health:
	@curl -sf http://localhost:8000/health/ready | python3 -m json.tool || (echo "app is not healthy"; exit 1)

seed:
	docker compose exec -T app alembic upgrade head
	docker compose exec -T app python -m tools.seed_database
	docker compose exec -T app python -m tools.ingest_knowledge

reindex:
	docker compose exec -T app python -m tools.ingest_knowledge

test:
	docker compose exec -T app pytest -q

eval:
	docker compose exec -T -e LOAD_TOKEN=$(LOAD_TOKEN) app python tools/eval_runner.py --config $(CONFIG) --split $(SPLIT) --runs $(RUNS)

load:
	docker compose exec -T -e LOAD_TOKEN=$(LOAD_TOKEN) app python tools/load_test.py --config $(CONFIG) --concurrency $(CONCURRENCY)

logs:
	docker compose logs -f --tail=100 app