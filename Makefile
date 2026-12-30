# Trenza — specification-package checks.
#
# This repository is a specification package: implementations live in their own
# repositories, never here. These targets validate the
# specification deliverables — the TLA+ models, the spec<->prose pairing, and
# the conformance fixtures. Requires python3 and a JRE on PATH. The pinned TLA+
# Tools jar is extracted from the shared image by `make install-tla` into tools/tla/tla2tools.jar
# (gitignored).

SHELL := /bin/bash
REPO_ROOT := $(patsubst %/,%,$(dir $(abspath $(lastword $(MAKEFILE_LIST)))))
PYTHON ?= python3

TLA_DIR := $(REPO_ROOT)/tools/tla
TLC_IMAGE := $(shell cat $(TLA_DIR)/image)
FIXTURE_VALIDATOR := $(REPO_ROOT)/tools/validate_fixtures.py

.DEFAULT_GOAL := help

.PHONY: help install-tla check-specs check-spec check-backrefs check-drift \
        check-fixtures check-signatures check-requirements check-public-text requirements-index check-probes check test-py \
        verify-evidence clean

help: ## Show the available targets
	@echo "Targets:"
	@echo "  make install-tla              Extract the shared toolchain image’s TLC jar"
	@echo "  make check-specs              Run TLC against every spec in specs/ (+ back-ref lint)"
	@echo "  make check-spec SPEC=<Module> Run TLC against a single spec"
	@echo "  make check-backrefs           Enforce the spec/prose pairing convention"
	@echo "  make check-drift              Fail a one-sided edit of a spec/prose pair"
	@echo "  make check-fixtures           Validate the conformance fixtures"
	@echo "  make check-signatures         Verify the real Ed25519/ES256 vectors + enrollment transcripts"
	@echo "  make check-requirements       Lint the requirement identifiers and fail on a stale index"
	@echo "  make check-public-text        Reject private names and links to internal files in public text"
	@echo "  make requirements-index       Regenerate docs/protocol/requirements.md from the tags"
	@echo "  make check-probes [PROBES=<json ...> [ONLY=<ids>]]  Run every model's mutation + reachability probes, or the named files (opt-in; not in check)"
	@echo "  make check                    Run check-specs, check-drift, check-fixtures, check-signatures, check-requirements and check-public-text"
	@echo "  make verify-evidence RECORD=<json> [CLAIM_STATES=<n>] [CLAIM_TRACE=<n>]  Reject a TLC claim lacking a completed-run record"
	@echo "  make test-py                  Run the linter unit tests (pytest)"
	@echo "  make clean                    Remove the TLA jar, TLC output and caches"

install-tla: $(TLA_DIR)/tla2tools.jar ## Obtain the shared runtime for the project evidence checks

$(TLA_DIR)/tla2tools.jar: $(TLA_DIR)/image
	@set -eu; tmp=$$(mktemp "$@.XXXXXX"); trap 'rm -f "$$tmp"' EXIT; \
	  docker run --rm --network none --entrypoint cat $(TLC_IMAGE) /opt/tlaplus/tla2tools.jar > "$$tmp"; \
	  mv "$$tmp" "$@"

check-specs: install-tla ## Run TLC against every spec in specs/
	@$(PYTHON) $(TLA_DIR)/check_specs.py --no-install

verify-evidence: ## Verify a published TLC run record — usage: make verify-evidence RECORD=build/tlc-evidence/X.json CLAIM_STATES=1234
	@if [ -z "$(RECORD)" ]; then echo "Usage: make verify-evidence RECORD=<json> [CLAIM_STATES=<n>] [CLAIM_TRACE=<n>]" >&2; exit 1; fi
	@$(PYTHON) $(TLA_DIR)/check_specs.py --verify-record "$(RECORD)" $(if $(CLAIM_STATES),--claim-distinct-states $(CLAIM_STATES)) $(if $(CLAIM_TRACE),--claim-trace-length $(CLAIM_TRACE))

check-spec: install-tla ## Run TLC against a single spec — usage: make check-spec SPEC=OutboxReplay
	@if [ -z "$(SPEC)" ]; then echo "Usage: make check-spec SPEC=<Module>" >&2; exit 1; fi
	@SPEC=$(SPEC) $(PYTHON) $(TLA_DIR)/check_specs.py --no-install

check-backrefs: ## Every spec lists its prose; every prose file back-references its spec
	@$(PYTHON) $(TLA_DIR)/check_backrefs.py --strict

check-drift: ## Fail a change that edits one side of a spec/prose pair without the other
	@$(PYTHON) $(TLA_DIR)/drift_check.py

check-fixtures: ## Validate the conformance fixtures and their declared expectations
	@$(PYTHON) "$(FIXTURE_VALIDATOR)" --repo-root "$(REPO_ROOT)"

check-signatures: ## Verify the real Ed25519/ES256 vectors and the signed enrollment transcripts (§4.7, §17.2.1, §17.2.4)
	@$(PYTHON) "$(REPO_ROOT)/tools/signature_vectors.py" verify

check-requirements: ## Every BCP 14 statement and schema rule unit carries a unique identifier; the index is current (PROTOCOL.md §1.3)
	@$(PYTHON) "$(REPO_ROOT)/tools/requirement_ids.py" --check

check-public-text: ## No private host, in-house name or link to an internal file in public text
	@$(PYTHON) "$(REPO_ROOT)/tools/check_public_text.py" --repo-root "$(REPO_ROOT)"

requirements-index: ## Regenerate docs/protocol/requirements.md from the requirement tags
	@$(PYTHON) "$(REPO_ROOT)/tools/requirement_ids.py" --write

PROBES ?= $(sort $(wildcard $(REPO_ROOT)/tools/tla/probes/*.json))
check-probes: install-tla ## Run mutation + reachability probes, each as its own -workers 1 TLC run (opt-in)
	@for p in $(PROBES); do $(PYTHON) $(TLA_DIR)/probe_runner.py "$$p" $(if $(ONLY),--only $(ONLY)) || exit 1; done

check: check-specs check-drift check-fixtures check-signatures check-requirements check-public-text ## Run the checks of a change (without the opt-in probes)
	@echo "All specification checks passed."

test-py: install-tla ## Run the linter + validator + signature unit tests
	@$(PYTHON) -m pytest $(REPO_ROOT)/tools -q

clean: ## Remove the TLA jar, TLC output and caches
	@rm -f $(TLA_DIR)/tla2tools.jar $(TLA_DIR)/tla2tools.jar.tmp
	@rm -rf specs/states specs/*.toolbox
	@find . -type d -name __pycache__ -prune -exec rm -rf {} +
	@find . -type d -name .pytest_cache -prune -exec rm -rf {} +
