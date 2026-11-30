.PHONY: install test lint check

install: ## Create the virtualenv with the test tools
	python3 -m venv .venv
	.venv/bin/pip install --quiet --upgrade pip
	.venv/bin/pip install --quiet -e ".[test]"

test: ## Run the tests
	.venv/bin/python -m pytest -q

lint: ## Lint the sources and tests
	.venv/bin/ruff check src tests

check: lint test ## Lint and test; gate a commit on this
