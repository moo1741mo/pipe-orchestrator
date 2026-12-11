PY ?= python3
DSN ?= postgresql://postgres:@/pipe?host=/tmp

.PHONY: install migrate seed paper test typecheck lint coverage mutation canary verify clean workflow-lint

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

# The workflow validator. scripts/workflow_lint.py is the offline half: it rejects an expression
# context used where GitHub does not allow it, which is the defect that made a whole workflow file
# invalid. actionlint is the wider half and is fetched at a pinned version, verified against a
# pinned digest and cached, so the check is reproducible rather than whatever is latest that day.
ACTIONLINT_VERSION ?= 1.7.7
ACTIONLINT_SHA256 ?= 023070a287cd8cccd71515fedc843f1985bf96c436b7effaecce67290e7e0757
ACTIONLINT_DIR ?= .cache/actionlint
ACTIONLINT ?= $(ACTIONLINT_DIR)/actionlint

workflow-lint:
	$(PY) scripts/workflow_lint.py .github/workflows
	@if [ ! -x "$(ACTIONLINT)" ]; then \
	  echo "fetching actionlint $(ACTIONLINT_VERSION)"; \
	  mkdir -p "$(ACTIONLINT_DIR)"; \
	  curl -sSL -o "$(ACTIONLINT_DIR)/actionlint.tar.gz" \
	    "https://github.com/rhysd/actionlint/releases/download/v$(ACTIONLINT_VERSION)/actionlint_$(ACTIONLINT_VERSION)_linux_amd64.tar.gz"; \
	  echo "$(ACTIONLINT_SHA256)  $(ACTIONLINT_DIR)/actionlint.tar.gz" | sha256sum -c -; \
	  tar -xzf "$(ACTIONLINT_DIR)/actionlint.tar.gz" -C "$(ACTIONLINT_DIR)" actionlint; \
	fi
	$(ACTIONLINT) -no-color .github/workflows/*.yml

verify: workflow-lint lint typecheck test coverage mutation
