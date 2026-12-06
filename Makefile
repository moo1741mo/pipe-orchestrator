PY ?= python3
DSN ?= postgresql://postgres:@/pipe?host=/tmp

.PHONY: install migrate seed paper test typecheck lint coverage mutation verify clean

install:
	$(PY) -m pip install -r requirements-dev.txt
	$(PY) -m pip install -e .

migrate:
	PIPE_DSN="$(DSN)" $(PY) -m pipe.cli db migrate up

seed:
	PIPE_DSN="$(DSN)" $(PY) -m pipe.cli registry seed

paper:
	PIPE_DSN="$(DSN)" $(PY) -m pipe.cli paper-run golden-synthetic

test:
	$(PY) -m pytest

typecheck:
	$(PY) -m mypy

lint:
	$(PY) -m ruff check src tests scripts

coverage:
	$(PY) -m pytest --cov=pipe --cov-report=term-missing

mutation:
	$(PY) tests/mutation/run_mutations.py

verify: lint typecheck test coverage mutation
