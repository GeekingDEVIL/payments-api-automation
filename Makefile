.PHONY: install test smoke regression lint fmt typecheck allure-serve allure-generate up down

install:
	pip install -e ".[dev]"

test:
	pytest -n auto

smoke:
	pytest -m smoke

regression:
	pytest -n auto -m "regression or negative or idempotency or webhooks or ledger or contract or resilience"

lint:
	ruff check . && ruff format --check .

fmt:
	ruff format . && ruff check --fix .

typecheck:
	mypy src tests

allure-generate:
	npx --yes allure-commandline@2.32.0 generate allure-results --clean -o allure-report

allure-serve:
	npx --yes allure-commandline@2.32.0 serve allure-results

up:
	docker compose up --build --abort-on-container-exit --exit-code-from tests

down:
	docker compose down -v
