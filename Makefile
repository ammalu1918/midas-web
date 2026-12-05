.PHONY: build lint test

HAS_FRONTEND := $(wildcard frontend/package.json)

build:
ifeq ($(HAS_FRONTEND),)
	@echo "frontend/package.json not found; skipping frontend build"
else
	npm --prefix frontend run build
endif

lint:
	uv run --project backend ruff check backend
	uv run --project backend mypy backend/midas_web
ifneq ($(HAS_FRONTEND),)
	npm --prefix frontend run lint
endif

test:
ifeq ($(MIDAS_WEB_TEST_DATABASE_URL),)
	docker compose up -d --wait test-db
endif
	uv run --project backend pytest backend
ifneq ($(HAS_FRONTEND),)
	npm --prefix frontend test -- --run
endif
