# help, devtools-update and coverage-tooling come from jmerhar/devtools; make fetches them on the
# first run and whenever devtools.toml changes.
.DEFAULT_GOAL := help
include .devtools/make/devtools.mk
.devtools/make/devtools.mk: devtools.toml bin/devtools-fetch.sh
	bin/devtools-fetch.sh

##@ Setup

install: ## Create the virtualenv with the test tools
	python3 -m venv .venv
	.venv/bin/pip install --quiet --upgrade pip
	.venv/bin/pip install --quiet -e ".[test]"

##@ Running

scan: ## Scan the LAN once and print the devices that answer
	.venv/bin/python -c "from tuya_discovery.__main__ import tinytuya_scanner; [print(ip, d.get('gwId'), d.get('version')) for ip, d in tinytuya_scanner().items()]"

##@ Testing

test: ## Run the suite (ARGS pass through to pytest)
	bin/test.sh $(ARGS)

coverage: ## Run the suite with coverage and print the summary
	.venv/bin/python -m coverage erase
	.venv/bin/python -m coverage run --source=tuya_discovery -m pytest -q
	.venv/bin/python -m coverage report -m --fail-under=$$(python3 -c "import tomllib;print(tomllib.load(open('coverage.toml','rb'))['suites']['backend'].get('gate',0))")
	.venv/bin/python -m coverage json -o coverage.json
	.venv/bin/python -m coverage html -d htmlcov

lint: ## ShellCheck, ruff, versions and generated files
	.devtools/bin/lint.sh

check: lint coverage ## Everything (gate a commit on this)

##@ Release

release: ## Cut a release from CHANGELOG.md (usage: make release VERSION=X.Y.Z; then push both)
	.devtools/bin/release.sh $(VERSION)
