# Agent Company platform. Python 3.10+ (Django 5.2: docs/decisions/015-django.md).
# install.sh's .venv when there is one, else the python3 on the PATH
PY ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)
COMPANY ?= clients/examples/demo-fastfood/company.yaml   # a real company: COMPANY=../clients/client-acme/company.yaml

VERSION ?= $(shell $(PY) -c "import agentco; print(agentco.__version__)")

.PHONY: setup install test pr-check loadtest catalog plan build web web-catalog docs pages pages-test pages-dev template clean

setup:              ## first time on a new machine: install into .venv and run the setup wizard
	./install.sh

install:            ## install the CLI and test tools in the current Python, and the commit guard (scripts/hooks)
	$(PY) -m pip install -e ".[runtime,dev]"
	-git config core.hooksPath scripts/hooks

test: pages         ## run all tests (no API key needed; a local PostgreSQL is: brew services start postgresql@17)
	$(PY) -m pytest -q

pr-check: pages     ## before a pull request: what this branch changes, checked (docs/mistakes.md), then every test
	$(PY) scripts/guard.py pr
	$(PY) -m pytest -q

loadtest:           ## the conversation system under load: 5 million messages, then every scenario (docs/load-testing.md)
	$(PY) scripts/loadtest.py

catalog:            ## list everything in the marketplace
	$(PY) -m agentco catalog

plan:               ## show what a company gets:  make plan COMPANY=path/to/company.yaml
	$(PY) -m agentco plan $(COMPANY)

build:              ## bundle next to the company file:  make build COMPANY=path/to/company.yaml
	$(PY) -m agentco build $(COMPANY) $(dir $(COMPANY))build

web-catalog:        ## refresh the catalog the web app reads (run after editing marketplace/)
	$(PY) -m agentco export-web web/js/catalog-data.js

docs:               ## regenerate docs/provenance.md from the catalog
	$(PY) -m agentco provenance > docs/provenance.md

web:                ## serve the web app on http://localhost:8080 (or just open web/index.html)
	cd web && $(PY) -m http.server 8080

pages:              ## build the web pages (frontend/, React) into agentco/apps/pages/static/app — never committed (needs Node 22+)
	cd frontend && npm ci && npm run build

pages-test:         ## the web pages' own tests (frontend/: Vitest)
	cd frontend && npm ci && npm test

pages-dev:          ## work on the web pages: http://127.0.0.1:5173/static/app/login.html, /api passed to ./bin/agentco ui
	cd frontend && npm run dev

template:           ## a clean copy for a new client's server: committed files only, checked for company data and secrets
	@test -z "$$(git status --porcelain)" || { echo "Uncommitted or untracked changes would be left out of the template: commit them first."; exit 1; }
	git archive --format=zip --prefix=agent-company/ -o ../agent-company-v$(VERSION).zip HEAD
	$(PY) scripts/check_template.py ../agent-company-v$(VERSION).zip

clean:
	rm -rf build data .pytest_cache
