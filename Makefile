PY ?= python3
DSN ?= postgresql://postgres:@/pipe?host=/tmp

.PHONY: install migrate seed paper test typecheck lint coverage mutation canary verify clean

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

# The real canary: all three scenarios through the production harness, each worker inside
# `unshare -rn` under `strace`. There is no CI-only variant and no skip path: when unshare, ip
# or strace is missing, tests/canary_harness.py REQUIRED_TOOLS refuses and names the capability,
# which fails this target.
canary:
	$(PY) -m pytest tests/test_m2_step7_canary.py -v

verify: lint typecheck test coverage mutation
