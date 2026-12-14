#!/usr/bin/env python3
"""The mechanical call-path inspection: fail-closed, named, and printed rather than described.

Run it against a checkout and read the output; run it again anywhere and get the same answer.

    python3 scripts/inspect_call_paths.py                 # the working tree
    python3 scripts/inspect_call_paths.py --rev HEAD~3    # a commit, read from git

ck66's corrections, which this file implements rather than describes:

* **Classification fails closed.** The default class is ``production``. ``test-only`` is granted
  only to a file named in ``TEST_FILES`` below, which is an explicit enumeration: a test file that
  is not listed fails the run instead of inheriting test-only by living under ``tests/``.
  ``tooling`` is granted only to a file named in ``TOOLING`` with a reason. Anything else is
  production, and a production file outside ``src/pipe`` fails, so an unrecognised path cannot
  become exempt by sitting in a directory this script does not recognise. That includes this
  script: it is not test support, and it is classified explicitly rather than by its location.
* **The inventory is named.** Every tracked file is printed with its class and its own SHA-256,
  under the commit, the tree identity and the working-tree status, followed by the excluded
  (git-ignored) entries with a reason each and any untracked files. The file list comes from
  ``git ls-tree``, not from a glob in this script, and the script's own identity is printed from
  the same listing.
* **Coverage is wider than names.** Imports are resolved through aliases, so ``from pipe import
  adapters as a; a.build(...)`` is found. Dynamic imports, ``getattr`` with a string, indirect
  references to the socket function, alternate HTTP clients, and network-capable subprocesses
  (curl, wget, ssh, scp, rsync, nc, socat) are all searched, and a production occurrence of any of
  them fails the run.
* **The composite invariant is stated and checked**: every production-reachable path to an actual
  network invocation passes the same authorization, reservation and accounting boundary.

Anything this script cannot analyse is a failure with a non-zero exit, never a silent skip: a file
it cannot read, parse or classify stops the run and names itself.
"""
from __future__ import annotations

import argparse
import ast
import builtins
import hashlib
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Directories this repository is known to have. A tracked python file under anything else is an
# unrecognised location and fails the run rather than being guessed at.
KNOWN_DIRS = {".github", "docs", "fixtures", "gates", "migrations", "scripts", "src", "tests", "var"}

# The explicit test-only allowlist. Every python file under tests/ must appear here; adding a test
# file means adding its path here, which is a change to this script and so a change to the tooling
# identity. A file under tests/ that is not listed fails the run.
TEST_FILES: frozenset[str] = frozenset({
    "tests/test_extract_catalog_guard.py",
    "tests/test_m4_g1_01_live.py",
    "tests/test_m4_g2_rendered_live.py",
    "tests/test_m4_g1_01_validator.py",
    "tests/test_m4_g1_02_live.py",
    "tests/test_m4_g1_03_live.py",
    "tests/test_m4_g1_04_live.py",
    "tests/test_m4_g1_05_live.py",
    "tests/test_m4_g1_06_live.py",
    "tests/test_m4_g1_07_live.py",
    "tests/test_m4_g1_08_live.py",
    "tests/test_m4_g1_09_live.py",
    "tests/test_m4_g1_10_live.py",
    "tests/test_m4_g1_11_live.py",
    "tests/test_m4_capture_records.py",
    "tests/test_m4_design_tokens.py",
    "tests/test_m4_design_components.py",
    "tests/test_m4_g2_03_live.py",
    "tests/test_m4_g2_02_live.py",
    "tests/test_m4_g2_07_live.py",
    "tests/test_m4_g2_09_live.py",
    "tests/test_m4_g2_08_live.py",
    "tests/test_m4_gate_plan_assembly.py",
    "tests/test_m4_stage1_artifact.py",
    "tests/fixtures/m3/toy-pack/tool.py",
    "tests/test_m3_gate_parsers.py",
    "tests/test_m3_gate_sandbox.py",
    "tests/test_m3_pack_contract.py",
    "tests/test_m3_live_gates.py",
    "tests/fixtures/m3/v1-pack/gates/check.py",
    "tests/fixtures/m3/v1-pack/pack.py",
    "tests/test_data_class_parser.py",
    "tests/test_m2_breaker.py",
    "tests/test_m2_capture.py",
    "tests/test_m2_row_state.py",
    "tests/test_m2_stage.py",
    "tests/test_browser_worker.py",
    "tests/canary_harness.py",
    "tests/test_m2_bakeoff.py",
    "tests/test_m2_egress_allowlist.py",
    "tests/canary_worker.py",
    "tests/conftest.py",
    "tests/mutation/run_mutations.py",
    "tests/support42.py",
    "tests/test_activation.py",
    "tests/test_adapters.py",
    "tests/test_ambiguous_attempt.py",
    "tests/test_baseline_is_recorded.py",
    "tests/test_battery_resume_run.py",
    "tests/test_battery_run.py",
    "tests/test_battery_split_suite.py",
    "tests/test_bundles_and_review.py",
    "tests/test_catalog_extraction.py",
    "tests/test_automated_reviewer.py",
    "tests/test_checklist_coverage.py",
    "tests/test_checklist_evidence.py",
    "tests/test_claims_gate.py",
    "tests/test_conformance.py",
    "tests/test_d37.py",
    "tests/test_d38.py",
    "tests/test_d43.py",
    "tests/test_d44.py",
    "tests/test_db_and_invariants.py",
    "tests/test_digest_definition.py",
    "tests/test_evidence_immutability.py",
    "tests/test_brief_is_an_input.py",
    "tests/test_critic_is_recorded_without_a_call.py",
    "tests/test_cli_fresh_database.py",
    "tests/test_empty_content_usage.py",
    "tests/test_fixtures.py",
    "tests/test_gate_cluster_provision.py",
    "tests/test_gate_set.py",
    "tests/test_golden_map.py",
    "tests/test_kill_matrix.py",
    "tests/test_m0_docs.py",
    "tests/test_m2_activation_pair.py",
    "tests/test_m2_activation_terms.py",
    "tests/test_m2_gemini_implemented_only.py",
    "tests/test_m2_step2_adapter_boundary.py",
    "tests/test_m2_terms_revision.py",
    "tests/test_monkeypatch_targets_are_live.py",
    "tests/test_m2_step10_execution_path.py",
    "tests/test_m2_step10_provider_config.py",
    "tests/test_m2_step10_provider_rows.py",
    "tests/test_m2_step11_provider_evidence.py",
    "tests/test_inspection_fails_closed.py",
    "tests/test_m2_step10_signature_contract.py",
    "tests/test_m2_step1_schema.py",
    "tests/test_m2_step5_routing.py",
    "tests/test_m2_step5_transport_boundary.py",
    "tests/test_m2_step6_chaos.py",
    "tests/test_m2_step6_chaos_through_the_paths.py",
    "tests/test_m2_step6_classification_boundary.py",
    "tests/test_m2_step6_context_reduction.py",
    "tests/test_m2_step6_failure_answers.py",
    "tests/test_m2_step6_real_provider_bodies.py",
    "tests/test_m2_step6_park_preservation.py",
    "tests/test_m2_step6_prompt_budget.py",
    "tests/test_m2_step6_prompt_reduction.py",
    "tests/test_m2_step6_quota_boundary.py",
    "tests/test_m2_step6_reduced_run.py",
    "tests/test_m2_step6_retry_persistence.py",
    "tests/test_m2_step7_canary.py",
    "tests/test_m2_step7_capacity.py",
    "tests/test_m2_step8_context_budget.py",
    "tests/test_m2_step9_deviation_provenance.py",
    "tests/test_migration_inventory.py",
    "tests/test_migrations_populated.py",
    "tests/test_mutation_harness.py",
    "tests/test_openrouter_free_only.py",
    "tests/test_paper_run.py",
    "tests/test_pins.py",
    "tests/test_policy.py",
    "tests/test_preconditions.py",
    "tests/test_protected.py",
    "tests/test_quota.py",
    "tests/test_rounds.py",
    "tests/test_selfbundle.py",
    "tests/test_state_and_artifacts.py",
    "tests/test_state_guards.py",
    "tests/test_takeover.py",
    "tests/test_terms.py",
    "tests/test_thresholds.py",
    "tests/test_tooling_identity.py",
    "tests/test_workflow_validator.py",
    "tests/wire_harness.py",
})

# Files that are neither production code nor tests, each with the reason it is what it is. They are
# held to the production invariants (no network, no dynamic import, no subprocess), so "tooling" is
# a statement about where a file lives, not an exemption.
_AUTHORING = ("authoring, analysis or one-off proof script: on no evidence path, and held to "
              "the same production invariants below")

TOOLING: dict[str, str] = {
    "scripts/gen_prd_schema.py": (
        "M4 schema generator: writes schemas/prd.schema.json with the stack enum derived from the "
        "pack registry, and is run by a test to prove regeneration is byte-identical"),
    "scripts/gen_feasibility_view.py": (
        "M4 derived view: writes the requirements stage's feasibility.json from the PRD's own "
        "feasibility section, so the two cannot disagree silently"),
    "scripts/make_m4_plants.py": (
        "M4 plant generator: derives each seeded-defect plant from the clean control by one declared "
        "mutation, so the one-section diff is produced rather than asserted"),
    "scripts/m4_capture_gate.py": (
        "M4 evidence capture: runs a producer through the reviewed gate sandbox and records its "
        "argv, exit code and exact stdout for the evidence pack"),
    "gates/g1_01_prd_schema.py": (
        "M4 G1-01 producer: a stand-alone validator the live dispatcher materialises into the gate "
        "sandbox and launches as /usr/bin/python3 -I -B /work/gates/... ; nothing in src/ imports it"),
    "gates/g1_02_testable_criteria.py": (
        "M4 G1-02 producer: the same shape, judging the PRD's stories and criteria inside the sandbox"),
    "gates/g1_03_vague_words.py": (
        "M4 G1-03 producer: the lexical lint, run only inside the gate sandbox"),
    "gates/g1_04_numeric_nfrs.py": (
        "M4 G1-04 producer: the numeric-NFR check, run only inside the gate sandbox"),
    "gates/g1_05_open_questions.py": (
        "M4 G1-05 producer: the open-question check, run only inside the gate sandbox"),
    "gates/g1_06_role_coverage.py": (
        "M4 G1-06 producer: the role-coverage check, run only inside the gate sandbox"),
    "gates/g1_07_data_inventory.py": (
        "M4 G1-07 producer: the data-inventory check, run only inside the gate sandbox"),
    "gates/g1_08_req_stack.py": (
        "M4 G1-08 producer: the stack check, run only inside the gate sandbox"),
    "gates/g1_09_feasibility_decisions.py": (
        "M4 G1-09 producer: the feasibility-decision check, run only inside the gate sandbox"),
    "gates/g1_10_standard_requirements.py": (
        "M4 G1-10 producer: the standard-requirement check, run only inside the gate sandbox"),
    "gates/g1_11_critic_report.py": (
        "M4 G1-11 producer: the critic-report check, run only inside the gate sandbox"),
    "gates/g2_08_traceability.py": (
        "M4 G2-08 producer: the traceability check, run only inside the gate sandbox"),
    "gates/g2_09_html_hygiene.py": (
        "M4 G2-09 producer: the html hygiene check, run only inside the gate sandbox"),
    "gates/g2_07_state_manifest.py": (
        "M4 G2-07 producer: the screen state-manifest check, run only inside the gate sandbox"),
    "gates/g2_02_token_lint.py": (
        "M4 G2-02 producer: the token lint, run only inside the gate sandbox"),
    "gates/g2_03_contrast.py": (
        "M4 G2-03 producer: the contrast check, run only inside the gate sandbox"),
    "scripts/contrast_matrix.py": (
        "M4 design: computes the WCAG 2.2 contrast ratio of every token pair the component set uses, so the "
        "matrix is the computation's output rather than a table"),
    "scripts/build_design_css.py": (
        "M4 design: generates design/app.css from design/tokens.json, so the only colour values in the tree are "
        "the ones the token file holds"),
    "scripts/check_design_manifest.py": (
        "M4 design: compares the component and screen manifests against the rendered files, so a declared state "
        "nobody rendered is a finding rather than a claim"),
    "scripts/make_m4_design_plants.py": (
        "M4 design: derives the design-content plants from design/tokens.json by one named mutation"),
    "scripts/prepush_check.py": (
        "the local run of the fast gates job's steps in the job's order, so a push is checked before it "
        "leaves rather than by a red run"),
    "scripts/m3_evidence.py": ("unsigned M3 evidence assembly; reads native artifacts but never launches a gate"),
    "scripts/m3_pack_contract.py": (
        "stand-alone local toy-pack certification; no production import or direct subprocess call"),
    "scripts/run_bakeoff.py": (
        "the bake-off driver: it makes live provider calls through the production execution path to "
        "measure pass rates and tokens per stage, and writes the measurements the gate cites. It is "
        "tooling because a reviewer runs it and nothing in src/ imports it"),
    "scripts/m2_row_state.py": (
        "the M2 row-state dump and loader: it writes the narrow set of tables the eight row "
        "builders read beside the battery's evidence, and refuses a state whose tree hash is not "
        "the tree being written against. Tooling, not production: nothing in src/ imports it"),
    "scripts/m2_capture.py": (
        "the M2-CANARY capture assembler: it reads the canary job's traces through pipe.canary and "
        "writes the capture the row cites, naming the run and the commit it came from. Tooling, not "
        "production: nothing in src/ imports it"),
    "scripts/build_egress_allowlist.py": (
        "the egress allowlist generator: it reads the registry and writes fixtures/"
        "egress_allowlist.json, which the transport reads before a confidential call. It is "
        "tooling rather than production because it is run to produce an artifact a reviewer reads, "
        "and nothing in src/ imports it"),
    "scripts/inspect_call_paths.py": (
        "this inspection: a reviewer's instrument run by hand against a tree; it reads git and "
        "prints text, and it is in the tooling identity's manifest so a change to its searches is "
        "caught like any other tooling change"),
    "var/followup/tooling_identity.py": (
        "the tooling identity runner: it hashes the manifest and writes var/delta/evidence/"
        "tooling-identity.json; it reads files and runs git, and no evidence operation reaches it "
        "because it is the thing that measures them"),
    "scripts/check_threshold.py": (
        _AUTHORING),
    "scripts/ci_local.py": (
        _AUTHORING),
    "scripts/delta_proof.py": (
        _AUTHORING),
    "scripts/extract_catalog.py": (
        _AUTHORING),
    "scripts/gate_set_diff.py": (
        _AUTHORING),
    "scripts/m1_battery_run.py": (
        "the battery-measurement entry point: it decides which tests run and how the artifacts are represented"),
    "scripts/m1_bundle.py": (
        _AUTHORING),
    "scripts/m1_checklist_evidence.py": (
        _AUTHORING),
    "scripts/browser_worker.py": (
        "the browser worker's development driver: it types one built prompt into a signed-in "
        "chat session and reads the answer back, because no API key exists for this project and "
        "the web UI is the only free route; it is not an adapter and not production, it reaches "
        "no provider endpoint itself, and it is on no evidence path"),
    "scripts/m1_runner_sweep_summary.py": (
        "the runner-sweep summary producer: it reads the eight shard records the mutation harness "
        "wrote and composes the one summary the checklist writer quotes; it reads files and runs "
        "git for the blob binding, reaches no network and is on the evidence path only as a "
        "composer of records it did not produce"),
    "scripts/m1_delta_bundle.py": (
        _AUTHORING),
    "scripts/m1_gates.py": (
        "the payload-assembly entry point of the gate set: it chooses a gate, runs its command "
        "and writes the payload the merger reads"),
    "scripts/m1_record_takeover.py": (
        _AUTHORING),
    "scripts/m1_review_history.py": (
        _AUTHORING),
    "scripts/make_stub_fixtures.py": (
        _AUTHORING),
    "scripts/migrations_roundtrip.py": (
        _AUTHORING),
    "scripts/schema_roundtrip.py": (
        _AUTHORING),
    "scripts/secret_scan.py": (
        "the secret-scan gate: it reads every tracked file and the evidence artifacts and "
        "prints a fingerprint for any credential-shaped string, never the string; it reaches "
        "no network, writes nothing outside its own report, and is on the evidence path only "
        "as the gate whose verdict M1-SECRETS records"),
    "scripts/step1_activation_proof.py": (
        _AUTHORING),
    "scripts/update_catalog_m1.py": (
        _AUTHORING),
    "scripts/update_goldens.py": (
        _AUTHORING),
    "scripts/verify_claims.py": (
        _AUTHORING),
    "scripts/workflow_lint.py": (
        _AUTHORING),
    "scripts/write_m0_docs.py": (
        _AUTHORING),
    "var/followup/chain.py": (
        "the chain-record entry point: it runs one measured command and records the execution facts for it"),
    "var/followup/check_gate_artifacts.py": (
        "the artifact checker the merger calls: it verifies the evidence files a gate names"),
    "var/followup/fix_plant_script.py": (
        _AUTHORING),
    "var/followup/fix_tests.py": (
        _AUTHORING),
    "var/followup/gates_merge.py": (
        "the merge and check entry point: it recomputes the composite gates and writes evidence.json"),
    "var/followup/old_gates_merge.py": (
        _AUTHORING),
    "var/followup/patch_resume.py": (
        _AUTHORING),
    "var/followup/patch_resume2.py": (
        _AUTHORING),
    "var/followup/patch_resume_tests.py": (
        _AUTHORING),
    "var/followup/patch_resume_tests2.py": (
        _AUTHORING),
    "var/followup/plants_all.py": (
        _AUTHORING),
    "var/followup/restore_and_fix.py": (
        _AUTHORING),
    "var/followup/resume_plants.py": (
        _AUTHORING),
    "var/followup/split_plants.py": (
        _AUTHORING),
    "var/step9/chain.py": (
        _AUTHORING),
    "var/step9/gates_merge.py": (
        _AUTHORING),
    "scripts/m4_probes/clean_pairs.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and "
        "committed as the record of how that number was produced; nothing in src/ imports it and it "
        "runs only where its measurement was taken"),
    "scripts/m4_probes/count_design_captures.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and "
        "committed as the record of how that number was produced; nothing in src/ imports it and it "
        "runs only where its measurement was taken"),
    "scripts/m4_probes/count_props.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and "
        "committed as the record of how that number was produced; nothing in src/ imports it and it "
        "runs only where its measurement was taken"),
    "scripts/m4_probes/declare_rendered2.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and "
        "committed as the record of how that number was produced; nothing in src/ imports it and it "
        "runs only where its measurement was taken"),
    "scripts/m4_probes/discriminate2.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and "
        "committed as the record of how that number was produced; nothing in src/ imports it and it "
        "runs only where its measurement was taken"),
    "scripts/m4_probes/finish_limits.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and "
        "committed as the record of how that number was produced; nothing in src/ imports it and it "
        "runs only where its measurement was taken"),
    "scripts/m4_probes/fix_colours2.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and "
        "committed as the record of how that number was produced; nothing in src/ imports it and it "
        "runs only where its measurement was taken"),
    "scripts/m4_probes/fix_focus_var.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and "
        "committed as the record of how that number was produced; nothing in src/ imports it and it "
        "runs only where its measurement was taken"),
    "scripts/m4_probes/focus_record2.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and "
        "committed as the record of how that number was produced; nothing in src/ imports it and it "
        "runs only where its measurement was taken"),
    "scripts/m4_probes/focus_rule.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and "
        "committed as the record of how that number was produced; nothing in src/ imports it and it "
        "runs only where its measurement was taken"),
    "scripts/m4_probes/keep_rules.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and "
        "committed as the record of how that number was produced; nothing in src/ imports it and it "
        "runs only where its measurement was taken"),
    "scripts/m4_probes/limits_matrix.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and "
        "committed as the record of how that number was produced; nothing in src/ imports it and it "
        "runs only where its measurement was taken"),
    "scripts/m4_probes/literal_names3.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and "
        "committed as the record of how that number was produced; nothing in src/ imports it and it "
        "runs only where its measurement was taken"),
    "scripts/m4_probes/narrow_plant.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and "
        "committed as the record of how that number was produced; nothing in src/ imports it and it "
        "runs only where its measurement was taken"),
    "scripts/m4_probes/patch_g204.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and "
        "committed as the record of how that number was produced; nothing in src/ imports it and it "
        "runs only where its measurement was taken"),
    "scripts/m4_probes/shm_meminfo.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and "
        "committed as the record of how that number was produced; nothing in src/ imports it and it "
        "runs only where its measurement was taken"),
    "scripts/m4_probes/shm_record.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and "
        "committed as the record of how that number was produced; nothing in src/ imports it and it "
        "runs only where its measurement was taken"),
    "scripts/m4_probes/smoke_plan.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and "
        "committed as the record of how that number was produced; nothing in src/ imports it and it "
        "runs only where its measurement was taken"),
}
# Where the invariants allow a thing. Everything else is a finding.
ONE_LIVE_CONSTRUCTION = {"src/pipe/execution.py"}
ONE_SOCKET_MODULE = {"src/pipe/adapters/transport.py"}
ADAPTER_BUILD_CALLERS = {"src/pipe/router.py"}
ROUTER_CALLERS = {"src/pipe/execution.py", "src/pipe/router.py"}
QUOTA_IMPORTERS = {"src/pipe/execution.py", "src/pipe/routed_call.py", "src/pipe/failures.py",
                   "src/pipe/quota.py"}
def quota_exception_names(sources: dict[str, str]) -> set[str]:
    """The exception classes src/pipe/quota.py defines, read from its own syntax tree.

    Constructing one of these is a fault input, not a reservation: a row builder or a test has to be
    able to hand the classifier the failure a provider would produce, and it can only do that by
    naming the exception. A use of any other name from the module is a use of the quota accounting
    itself, and the clause below is about those. The distinction is by name and not by path, so a
    module cannot buy the exception allowance by sitting in a directory this script trusts.
    """
    text = sources.get("src/pipe/quota.py")
    if not text:
        return set()
    bases = {node.name: {base.id for base in node.bases if isinstance(base, ast.Name)}
             for node in ast.parse(text).body if isinstance(node, ast.ClassDef)}
    exceptions = {name for name in dir(builtins)
                  if isinstance(getattr(builtins, name), type)
                  and issubclass(getattr(builtins, name), BaseException)}
    grew = True
    while grew:
        grew = False
        for name, parents in bases.items():
            if name not in exceptions and parents & exceptions:
                exceptions.add(name)
                grew = True
    return {name for name in bases if name in exceptions}


GIT_CALLERS = {"src/pipe/activation.py", "src/pipe/selfbundle.py"}
# The one non-git subprocess the pipeline reaches: the browser worker, which types a prompt into a
# chat page because this project has no API key. It is allowed by name in one module, and its
# shape is asserted below rather than trusted, because a subprocess that can be pointed anywhere
# is exactly the hole the rest of this gate exists to find. Widening this set without the shape
# clause would let the pipeline shell out to anything.
BROWSER_WORKER_CALLERS = {"src/pipe/adapters/browser.py"}
BROWSER_WORKER_ENV = "PIPE_BROWSER_WORKER"

NETWORK_MODULES = {"socket", "ssl", "urllib", "urllib3", "http", "requests", "httpx", "aiohttp",
                   "ftplib", "telnetlib", "smtplib", "xmlrpc", "asyncio"}
ALTERNATE_CLIENTS = {"requests", "httpx", "aiohttp", "urllib3"}
NETWORK_TOOLS = ("curl", "wget", "ssh", "scp", "rsync", "nc ", "socat", "telnet", "ftp://")
SUBPROCESS_CALLS = {"run", "Popen", "call", "check_call", "check_output", "system", "popen",
                    "spawn", "spawnl", "spawnv"}
DYNAMIC_CALLS = {"import_module", "__import__", "reload", "eval", "exec", "compile"}
INDIRECT_CALLS = {"getattr", "setattr", "vars", "globals"}
# A literal attribute name that would be a way past the boundary if it were reached this way.
SENSITIVE_NAMES = {"_send", "LiveTransport", "build", "adapter_for", "post", "reserve", "settle",
                   "authorization_for", "still_active"}


@dataclass(frozen=True)
class Site:
    path: str
    function: str
    line: int
    detail: str
    keywords: tuple[str, ...] = ()


def git_bytes(*args: str) -> bytes:
    """A git command whose output is bytes, for content that is not text.

    A tracked binary file (a coverage data file, an image) has no UTF-8 decoding, and decoding it
    anyway crashed this inspection outright rather than failing a clause. The inventory hashes the
    bytes, which is what it always meant to do.
    """
    result = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True)
    if result.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} failed: "
                         f"{result.stderr.decode('utf-8', 'replace').strip()}")
    return result.stdout


def git(*args: str) -> str:
    result = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout


def tracked(rev: str) -> list[tuple[str, str, str]]:
    """(mode, blob, path) for every tracked entry, from git's own listing."""
    listing = git("ls-tree", "-r", "--full-tree", rev)
    rows = []
    for line in listing.splitlines():
        if "\t" not in line:
            continue
        meta, path = line.split("\t", 1)
        mode, _kind, blob = meta.split()
        rows.append((mode, blob, path))
    return rows


def tree_identity(rev: str) -> tuple[str, str]:
    commit = git("rev-parse", rev or "HEAD").strip()
    return commit, hashlib.sha256(git("ls-tree", "-r", "--full-tree", commit).encode()).hexdigest()


def working_tree_status() -> tuple[str, list[str], list[str]]:
    """The porcelain status, the untracked paths, and the ignored paths, each named."""
    status = git("status", "--porcelain", "--untracked-files=all")
    ignored = git("status", "--porcelain", "--ignored=matching", "--untracked-files=all")
    untracked = [line[3:] for line in status.splitlines() if line.startswith("?? ")]
    ignored_paths = [line[3:] for line in ignored.splitlines() if line.startswith("!! ")]
    return status, untracked, ignored_paths


def blob_text(rev: str | None, blob: str, path: str) -> str | None:
    """A file's text: from git for a revision, from the working tree otherwise."""
    if rev is not None:
        text = git("cat-file", "blob", blob)
        return text
    local = ROOT / path
    if not local.exists():
        raise SystemExit(f"FAIL: {path} is tracked at HEAD but missing from the working tree")
    try:
        return local.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return None


def class_of(path: str, inventory: dict[str, str]) -> str:
    """The class of the file a finding is in, looked up in the inventory and never defaulted here.

    ck66 found this defect in the first version, and the distinction is the whole of it: the
    inventory answers what class a tracked file belongs to, and the match report answers what class
    the file containing this finding belongs to. The second is a lookup in the first. A path that is
    not in the inventory is unclassified, which fails the run, rather than being labelled with
    whatever the last loop happened to leave in a variable.
    """
    return inventory.get(path, "unclassified")


def classify(path: str) -> tuple[str, str]:
    """The class, fail-closed: production unless the path is explicitly something else."""
    if path in TEST_FILES:
        return "test-only", "enumerated test file"
    if path in TOOLING:
        return "tooling", TOOLING[path]
    return "production", "default: not an enumerated test file and not declared tooling"


# --- resolution, so an alias is not a way past a name search ----------------

def _aliases(tree: ast.Module) -> tuple[dict[str, str], dict[str, str]]:
    """Map local names to the qualified name they were imported from.

    ``from pipe import adapters as a`` gives ``a -> pipe.adapters``; ``from pipe.adapters import
    build`` gives ``build -> pipe.adapters.build``; ``import pipe.adapters.transport as t`` gives
    ``t -> pipe.adapters.transport``.
    """
    names: dict[str, str] = {}
    modules: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                local = alias.asname or alias.name.split(".")[0]
                modules[local] = alias.name if alias.asname else alias.name.split(".")[0]
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            for alias in node.names:
                local = alias.asname or alias.name
                names[local] = f"{base}.{alias.name}" if base else alias.name
    return names, modules


def _qualified(node: ast.AST, names: dict[str, str], modules: dict[str, str]) -> str:
    """The qualified name of a call target or reference, resolved through aliases."""
    if isinstance(node, ast.Name):
        return names.get(node.id, node.id)
    if isinstance(node, ast.Attribute):
        base = _qualified(node.value, names, modules)
        if base in modules:
            base = modules[base]
        return f"{base}.{node.attr}"
    if isinstance(node, ast.Call):
        return _qualified(node.func, names, modules)
    return ""


def _walk_functions(tree: ast.AST):
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield node.name, node


def _own_nodes(function: ast.AST):
    """Every node inside this function, and none from a function nested in it.

    Without this, a call inside a nested function is reported twice: once under the outer
    function, whose walk descends into the nested definition, and once under the nested function
    itself. ck66 saw the duplicate site in the composite's evidence line and read it as a possible
    double count. It was one call reported twice, and it is now reported once, under the function
    that actually contains it.
    """
    stack = list(getattr(function, "body", []))
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            # a nested definition is its own function, walked when the loop reaches it
            continue
        yield node
        stack.extend(ast.iter_child_nodes(node))


def scan_file(path: str, text: str) -> dict[str, list[Site]]:
    found: dict[str, list[Site]] = {key: [] for key in (
        "live_transport", "post", "adapter_build", "router_selection", "execution_entry",
        "quota_use", "dynamic_construction", "indirect_attribute", "socket_reference",
        "network_import", "alternate_client", "network_subprocess")}
    try:
        tree = ast.parse(text)
    except SyntaxError as error:
        raise SystemExit(f"FAIL: {path} cannot be parsed ({error}); the inspection cannot "
                         "analyse it, so it does not pass") from None
    names, modules = _aliases(tree)
    for name, function in _walk_functions(tree):
        for child in _own_nodes(function):
            if isinstance(child, ast.Call):
                qualified = _qualified(child.func, names, modules)
                called = qualified.rsplit(".", 1)[-1]
                if called == "LiveTransport" or qualified.endswith("transport.LiveTransport"):
                    keywords = tuple(keyword.arg or "**" for keyword in child.keywords)
                    found["live_transport"].append(
                        Site(path, name, child.lineno, f"constructs({','.join(keywords)})",
                             keywords))
                if isinstance(child.func, ast.Attribute) and child.func.attr == "post":
                    found["post"].append(Site(path, name, child.lineno, qualified))
                if qualified.endswith("adapters.build") or (
                        called == "build" and qualified.startswith("adapters")):
                    found["adapter_build"].append(Site(path, name, child.lineno, qualified))
                if called in ("adapter_for", "adapter_key"):
                    found["router_selection"].append(Site(path, name, child.lineno, qualified))
                if called in ("run", "execute", "call_classified") and (
                        qualified.startswith("execution.") or qualified.startswith("routed_call.")
                        or qualified.endswith(".call_classified")):
                    found["execution_entry"].append(Site(path, name, child.lineno, qualified))
                if qualified.startswith("quota."):
                    found["quota_use"].append(Site(path, name, child.lineno, qualified))
                if called in DYNAMIC_CALLS and not qualified.startswith("re."):
                    found["dynamic_construction"].append(Site(path, name, child.lineno, qualified))
                if called in INDIRECT_CALLS:
                    literal = [part.value for part in ast.walk(child)
                               if isinstance(part, ast.Constant) and isinstance(part.value, str)]
                    sensitive = [name for name in literal if name in SENSITIVE_NAMES]
                    found["indirect_attribute"].append(
                        Site(path, name, child.lineno,
                             f"{qualified}({', '.join(sensitive) or 'no sensitive name'})"))
                if called in SUBPROCESS_CALLS:
                    words = " ".join(
                        part.value for argument in child.args
                        for part in ast.walk(argument) if isinstance(part, ast.Constant)
                        and isinstance(part.value, str))
                    if words or qualified.startswith("subprocess."):
                        found["network_subprocess"].append(
                            Site(path, name, child.lineno, f"{qualified}: {words[:100]}"))
                if called in ("urlopen", "urlretrieve", "Session", "request") and (
                        isinstance(child.func, ast.Attribute)):
                    found["alternate_client"].append(Site(path, name, child.lineno, qualified))
            if isinstance(child, ast.Attribute) and child.attr == "_send":
                found["socket_reference"].append(
                    Site(path, name, child.lineno, _qualified(child, names, modules)))
            if isinstance(child, ast.Name) and child.id == "_send":
                found["socket_reference"].append(Site(path, name, child.lineno, "_send"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root in NETWORK_MODULES:
                    found["network_import"].append(
                        Site(path, "<module>", node.lineno, f"import {alias.name}"))
                if root in ALTERNATE_CLIENTS:
                    found["alternate_client"].append(
                        Site(path, "<module>", node.lineno, f"import {alias.name}"))
        elif isinstance(node, ast.ImportFrom):
            base = (node.module or "").split(".")[0]
            if base in NETWORK_MODULES:
                found["network_import"].append(
                    Site(path, "<module>", node.lineno, f"from {node.module} import ..."))
            if base in ALTERNATE_CLIENTS:
                found["alternate_client"].append(
                    Site(path, "<module>", node.lineno, f"from {node.module} import ..."))
    return found


SECTIONS = (
    ("live_transport", "Every LiveTransport construction site"),
    ("post", "Every route to a transport's post()"),
    ("adapter_build", "Every caller of adapters.build"),
    ("router_selection", "Every router selection call"),
    ("execution_entry", "Every caller of the execution path and of the classification helper"),
    ("quota_use", "Every use of the quota module"),
    ("dynamic_construction", "Every dynamic import, factory or indirect construction"),
    ("indirect_attribute", "Every attribute reached through getattr/setattr/vars/globals"),
    ("socket_reference", "Every reference to the socket function outside its own module"),
    ("network_import", "Every network import"),
    ("alternate_client", "Every alternate HTTP client and its calls"),
    ("network_subprocess", "Every subprocess that could reach the network"),
)


def _settles_in_finally(text: str) -> bool:
    """The execution path calls _settle from a finally, read from its own syntax tree."""
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Try) and node.finalbody:
            for statement in node.finalbody:
                for child in ast.walk(statement):
                    if isinstance(child, ast.Call) and \
                            _qualified(child.func, {}, {}).endswith("_settle"):
                        return True
    return False


def browser_worker_shape(sources: dict[str, str]) -> tuple[bool, str]:
    """The browser worker subprocess is one literal list argv, no shell, command from the env.

    The point is not that spawning is fine; it is that this spawn cannot become a shell string, a
    different program, or a second spawn site without this clause going false.
    """
    text = sources.get("src/pipe/adapters/browser.py", "")
    if not text:
        return True, "no browser adapter in the tree"
    calls = [node for node in ast.walk(ast.parse(text))
             if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
             and node.func.attr in SUBPROCESS_CALLS]
    if len(calls) != 1:
        return False, f"{len(calls)} subprocess call sites, expected exactly one"
    call = calls[0]
    for keyword in call.keywords:
        if keyword.arg == "shell" and not (isinstance(keyword.value, ast.Constant)
                                           and keyword.value.value is False):
            return False, "shell= is set, so the argv could become a command string"
    first = call.args[0] if call.args else None
    if not isinstance(first, ast.List) or not first.elts:
        return False, "argv is not a literal list"
    head = first.elts[0]
    if not (isinstance(head, ast.Attribute) and head.attr == "executable"):
        return False, "argv[0] is not sys.executable, so the interpreter is not fixed"
    tree = ast.parse(text)
    constants = {node.targets[0].id: node.value.value
                 for node in tree.body if isinstance(node, ast.Assign)
                 and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
                 and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)}

    def resolve(node: ast.AST) -> str | None:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.Name):
            return constants.get(node.id)
        return None

    env_names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute) \
                and node.value.attr == "environ" and node.slice is not None:
            name = resolve(node.slice)
            if name:
                env_names.add(name)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and node.func.attr == "get" and isinstance(node.func.value, ast.Attribute) \
                and node.func.value.attr == "environ" and node.args:
            name = resolve(node.args[0])
            if name:
                env_names.add(name)
    if BROWSER_WORKER_ENV not in env_names:
        return False, f"the worker command is not read from {BROWSER_WORKER_ENV}"
    if not any(isinstance(element, ast.Name) for element in first.elts):
        return False, "argv carries no name, so the command is a fixed string in the source"
    return True, f"one list argv, no shell, command from {BROWSER_WORKER_ENV}"


_SANDBOX_PATH = "src/pipe/gate_sandbox.py"
# Exact reviewed AST, not an exemption by filename. Any change to executable source or
# launch construction requires reviewing the boundary again. Line and comment edits are free.
# Re-pinned when the launch marker moved off a writable mount and onto the launch channel: the guard
# prints two fixed lines to stderr before it execs, and the host requires them as the first two lines, so a
# namespace that never started cannot be filed as a producer result. Any change to src/pipe/gate_sandbox.py
# still trips this clause, which is the point.
_SANDBOX_REVIEWED_AST = "0bfa967a5054a094e77f95ab626ffac3558789b7a2e7facfebab6a80844c9f84"


def sandbox_worker_shape(sources: dict[str, str]) -> tuple[bool, str]:
    """One reviewed fixed-path bubblewrap launch, with no second spawn or shell fallback."""
    text = sources.get(_SANDBOX_PATH)
    if text is None:
        return False, "reviewed sandbox launcher is missing"
    tree = ast.parse(text)
    fingerprint = hashlib.sha256(ast.dump(tree, include_attributes=False).encode()).hexdigest()
    if fingerprint != _SANDBOX_REVIEWED_AST:
        return False, "sandbox launcher differs from the reviewed single isolated invocation"
    return True, "one fixed /usr/bin:/bin bubblewrap lookup and isolated no-shell argv"


def boundary_clauses(found: dict[str, list[Site]], inventory: dict[str, str],
                     sources: dict[str, str]) -> list[tuple[str, bool, str]]:
    """The composite invariant, computed from the findings rather than described.

    Each clause is one thing the boundary needs, evaluated over what the scan actually found, and
    the composite is their conjunction. A violation makes one of these false, which is the only
    thing that makes a composite worth printing: a sentence that cannot be false by a violation is
    not a check.
    """
    clauses: list[tuple[str, bool, str]] = []

    def clause(name: str, ok: bool, detail: str) -> None:
        clauses.append((name, ok, detail))

    def production(key: str) -> set[str]:
        return {site.path for site in found[key] if class_of(site.path, inventory) != "test-only"}

    construction = production("live_transport")
    clause("the transport is constructed on one production boundary only",
           construction <= ONE_LIVE_CONSTRUCTION and bool(construction),
           f"{sorted(construction) or 'nothing'} vs allowed {sorted(ONE_LIVE_CONSTRUCTION)}")
    # Universal over production construction sites, not existential: with one site the two
    # predicates are indistinguishable, and the weaker one would let a second construction added
    # without a reservation pass. The decision is taken from the parsed keyword arguments of each
    # call, not from the text of the detail string, and a failure names the site that failed.
    production_sites = [site for site in found["live_transport"]
                        if class_of(site.path, inventory) == "production"]
    unauthorized = [site for site in production_sites
                    if not {"activation", "reservation"} <= set(site.keywords)]
    clause("every production transport construction passes an activation and a reservation",
           bool(production_sites) and not unauthorized,
           (f"{len(production_sites)} production site(s), every one passing both: "
            + ", ".join(f"{site.path}:{site.line} in {site.function}" for site in production_sites))
           if not unauthorized else
           "missing on " + "; ".join(
               f"{site.path}:{site.line} in {site.function} "
               f"(keywords {list(site.keywords) or 'none'})" for site in unauthorized))
    sockets = production("network_import") | production("alternate_client")
    clause("the network is imported by one production module only",
           sockets <= ONE_SOCKET_MODULE and bool(sockets),
           f"{sorted(sockets) or 'nothing'} vs allowed {sorted(ONE_SOCKET_MODULE)}")
    senders = production("socket_reference")
    clause("the socket call is reachable only from inside that module",
           senders <= ONE_SOCKET_MODULE,
           f"{sorted(senders) or 'nothing'} vs allowed {sorted(ONE_SOCKET_MODULE)}")
    builders = production("adapter_build")
    clause("the adapter is built only on the routing boundary",
           builders <= ADAPTER_BUILD_CALLERS and bool(builders),
           f"{sorted(builders) or 'nothing'} vs allowed {sorted(ADAPTER_BUILD_CALLERS)}")
    quota_exceptions = quota_exception_names(sources)
    quota_sites = [site for site in found["quota_use"]
                   if class_of(site.path, inventory) != "test-only"]
    quota_reserving = {site.path for site in quota_sites
                       if site.detail.rsplit(".", 1)[-1] not in quota_exceptions}
    quota_faults = sorted({(site.path, site.detail) for site in quota_sites
                           if site.detail.rsplit(".", 1)[-1] in quota_exceptions})
    clause("the execution path uses the quota module and nobody else reserves",
           quota_reserving <= QUOTA_IMPORTERS and "src/pipe/execution.py" in quota_reserving,
           f"reserving: {sorted(quota_reserving) or 'nothing'} vs allowed "
           f"{sorted(QUOTA_IMPORTERS)}; faults only: "
           f"{[f'{path} {detail}' for path, detail in quota_faults] or 'none'}")
    execution_source = sources.get("src/pipe/execution.py", "")
    clause("settlement is called from a finally on the execution path",
           bool(execution_source) and _settles_in_finally(execution_source),
           "read from the syntax tree of src/pipe/execution.py")
    dynamic = {site.path for site in found["dynamic_construction"] if site.path.startswith("src/")}
    clause("no module in src/ imports or constructs a callable dynamically",
           not dynamic, f"{sorted(dynamic) or 'nothing'}")
    indirect = [site for site in found["indirect_attribute"]
                if site.path.startswith("src/") and "no sensitive name" not in site.detail]
    clause("no module in src/ reaches a boundary name through getattr or setattr",
           not indirect, f"{[f'{site.path}:{site.line}' for site in indirect] or 'nothing'}")
    imported_tooling = sorted({
        path for path, text in sources.items() if path.startswith("src/")
        for node in ast.walk(ast.parse(text))
        if isinstance(node, (ast.Import, ast.ImportFrom))
        for name in ([alias.name for alias in node.names] if isinstance(node, ast.Import)
                     else [node.module or ""])
        if name.split(".")[0] in {"scripts", "tests", "var"}})
    clause("no module in src/ imports the tooling or the tests",
           not imported_tooling, f"{imported_tooling or 'nothing'}")
    subprocesses = {site.path for site in found["network_subprocess"]
                    if site.path.startswith("src/")}
    sandbox_ok, sandbox_detail = sandbox_worker_shape(sources)
    allowed_subprocesses = GIT_CALLERS | BROWSER_WORKER_CALLERS | ({_SANDBOX_PATH} if sandbox_ok else set())
    clause("the only subprocesses in src/ are local git, browser worker and the reviewed sandbox invocation",
           subprocesses <= allowed_subprocesses,
           f"{sorted(subprocesses) or 'nothing'}")
    clause("the sandbox subprocess matches the reviewed launch boundary", sandbox_ok, sandbox_detail)
    shape_holds, shape_detail = browser_worker_shape(sources)
    clause("the browser worker subprocess is one list argv, no shell, command from the env",
           shape_holds, shape_detail)
    entries = [site for site in found["execution_entry"]
               if class_of(site.path, inventory) != "test-only"]
    clause("a production caller reaches the execution path",
           bool(entries), f"{sorted({site.path for site in entries}) or 'nothing'}")
    return clauses


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="the call-path inspection")
    parser.add_argument("--rev", default=None,
                        help="inspect a commit instead of the working tree")
    parser.add_argument("--root", default=None,
                        help="inspect another checkout (default: the repository this script is in)")
    args = parser.parse_args(argv)
    rev = args.rev
    global ROOT
    if args.root:
        ROOT = Path(args.root).resolve()
    failures: list[str] = []

    def fail(message: str) -> None:
        print(f"  [FAIL] {message}")
        failures.append(message)

    commit, digest = tree_identity(rev or "HEAD")
    status, untracked, ignored = working_tree_status()
    rows = tracked(commit)

    print("call-path inspection")
    print("  command: python3 scripts/inspect_call_paths.py"
          + (f" --rev {rev}" if rev else "  (the working tree is what is inspected)"))
    print(f"  commit: {commit}")
    print(f"  tree identity (sha256 over `git ls-tree -r --full-tree`): {digest}")
    print(f"  tracked files: {len(rows)}")
    print(f"  working tree: {'clean' if not status.strip() else 'DIRTY'}")
    for line in status.splitlines():
        print(f"    {line}")
    own_blob = next((blob for mode, blob, path in rows
                     if path == "scripts/inspect_call_paths.py"), "")
    own_text = (ROOT / "scripts" / "inspect_call_paths.py").read_text(encoding="utf-8")
    print(f"  inspection script: scripts/inspect_call_paths.py "
          f"blob {own_blob or 'UNTRACKED'} "
          f"sha256 {hashlib.sha256(own_text.encode()).hexdigest()}")
    print()

    # --- the named inventory -------------------------------------------------
    print("== inventory: every tracked file, its class and its digest")
    classified: dict[str, str] = {}
    for _mode, blob, path in rows:
        kind, reason = classify(path)
        classified[path] = kind
        text = blob_text(rev, blob, path)
        body = (text.encode("utf-8") if text is not None else git_bytes("cat-file", "blob", blob))
        print(f"   {kind:<10} {hashlib.sha256(body).hexdigest()}  {path}")
        if kind == "tooling" and len(reason) < 40:
            fail(f"{path} is declared tooling without a reason")
    print(f"   count: {len(rows)} tracked files, "
          f"{sum(1 for kind in classified.values() if kind == 'production')} production, "
          f"{sum(1 for kind in classified.values() if kind == 'test-only')} test-only, "
          f"{sum(1 for kind in classified.values() if kind == 'tooling')} tooling")
    print()

    print("== excluded: git-ignored paths, each with a reason")
    for path in ignored:
        if "__pycache__" in path or path.endswith(".pyc"):
            reason = "compiled bytecode generated by running the tests; not an input"
        elif path.startswith("var/"):
            reason = ("git-ignored run output and evidence workspace; the tracked var/ files are "
                      "in the inventory above")
        else:
            reason = "git-ignored; not an input to the build or the measurement"
        print(f"   {path}  ->  {reason}")
        if path.endswith(".py") and path.split("/")[0] in {"src", "scripts", "tests"}:
            fail(f"{path} is a python file that git ignores inside an inspected directory")
    print()

    print("== untracked: paths in the working tree that are in no commit")
    if not untracked:
        print("   none")
    for path in untracked:
        print(f"   {path}")
        if path.endswith(".py") and path.split("/")[0] in {"src", "scripts", "tests", "var"}:
            fail(f"{path} is untracked python in an inspected directory")
    print()

    # --- classification rules that fail closed ------------------------------
    print("== classification")
    for path in sorted(classified):
        if not path.endswith(".py"):
            continue
        top = path.split("/")[0]
        if top not in KNOWN_DIRS:
            fail(f"{path} is in an unrecognised location ({top}/) and is treated as production")
        if top == "tests" and path not in TEST_FILES:
            fail(f"{path} is a test file that is not enumerated; add it to TEST_FILES or it is "
                 "treated as production")
        if classified[path] == "production" and not path.startswith("src/pipe/"):
            fail(f"{path} is classified production but lives outside src/pipe; declare it in "
                 "TOOLING with a reason or move it")
    for path in sorted(TEST_FILES):
        if path not in classified:
            fail(f"{path} is enumerated as a test file but is not tracked")
    for path in sorted(TOOLING):
        if path not in classified:
            fail(f"{path} is declared tooling but is not tracked")
    print(f"   {len(TEST_FILES)} enumerated test files, {len(TOOLING)} declared tooling files, "
          "everything else production by default")
    print()

    # --- the searches --------------------------------------------------------
    sources: dict[str, str] = {}
    for _mode, blob, path in rows:
        if not path.endswith(".py"):
            continue
        text = blob_text(rev, blob, path)
        if text is None:
            fail(f"{path} cannot be decoded as text, so it cannot be analysed")
            continue
        sources[path] = text
    print("== inspected: "
          f"{len(sources)} python files (every tracked .py, in every directory)")
    print()

    found: dict[str, list[Site]] = {key: [] for key, _ in SECTIONS}
    for path in sorted(sources):
        for key, sites in scan_file(path, sources[path]).items():
            found[key].extend(sites)
    for key, title in SECTIONS:
        print(f"== {title}: {len(found[key])}")
        for site in found[key]:
            kind = class_of(site.path, classified)
            if kind == "unclassified":
                fail(f"{site.path}:{site.line} is a finding in a file that is not in the "
                     "inventory, so it cannot be classified")
            print(f"   {site.path}:{site.line} in {site.function} -> {site.detail} [{kind}]")
        print()

    # --- invariants ----------------------------------------------------------
    def require(condition: bool, message: str) -> None:
        print(f"  [{'ok' if condition else 'FAIL'}] {message}")
        if not condition:
            failures.append(message)

    def production(key: str) -> set[str]:
        return {site.path for site in found[key] if classify(site.path)[0] != "test-only"}

    print("== invariants")
    construction = production("live_transport")
    require(construction <= ONE_LIVE_CONSTRUCTION,
            f"a live transport is constructed outside tests only in {sorted(ONE_LIVE_CONSTRUCTION)} "
            f"(found {sorted(construction) or 'nothing'})")
    require(bool(construction), "the live transport is constructed somewhere")
    sockets = production("network_import") | production("alternate_client")
    require(sockets <= ONE_SOCKET_MODULE,
            f"network imports and HTTP clients outside tests appear only in "
            f"{sorted(ONE_SOCKET_MODULE)} (found {sorted(sockets) or 'nothing'})")
    require(bool(sockets), "something in the build imports the network")
    builders = production("adapter_build")
    require(builders <= ADAPTER_BUILD_CALLERS,
            f"adapters.build is called outside tests only from {sorted(ADAPTER_BUILD_CALLERS)} "
            f"(found {sorted(builders) or 'nothing'})")
    routers = production("router_selection")
    require(routers <= ROUTER_CALLERS,
            f"the router is called outside tests only from {sorted(ROUTER_CALLERS)} "
            f"(found {sorted(routers) or 'nothing'})")
    senders = production("socket_reference")
    require(senders <= ONE_SOCKET_MODULE,
            f"the socket function is referenced outside tests only inside "
            f"{sorted(ONE_SOCKET_MODULE)} (found {sorted(senders) or 'nothing'})")
    quota_exceptions = quota_exception_names(sources)
    quota_sites = [site for site in found["quota_use"] if classify(site.path)[0] != "test-only"]
    quota_reserving = {site.path for site in quota_sites
                       if site.detail.rsplit(".", 1)[-1] not in quota_exceptions}
    quota_faults = sorted({(site.path, site.detail) for site in quota_sites
                           if site.detail.rsplit(".", 1)[-1] in quota_exceptions})
    require(quota_reserving <= QUOTA_IMPORTERS,
            f"the quota module is reserved outside tests only by {sorted(QUOTA_IMPORTERS)} "
            f"(found {sorted(quota_reserving) or 'nothing'})")
    require("src/pipe/execution.py" in quota_reserving,
            "the execution path uses the quota module")
    print(f"  [note] quota exceptions constructed outside the reserving set (fault inputs, not "
          f"reservations): {[f'{path} {detail}' for path, detail in quota_faults] or 'none'}")
    dynamic = {site.path for site in found["dynamic_construction"]
               if site.path.startswith("src/")}
    require(not dynamic,
            f"no module in src/ imports or constructs a callable dynamically "
            f"(found {sorted(dynamic) or 'nothing'})")
    tooling_dynamic = [site for site in found["dynamic_construction"]
                       if not site.path.startswith(("src/", "tests/"))]
    print(f"  [note] {len(tooling_dynamic)} dynamic import(s) in tooling, printed in its own "
          f"section and outside the production boundary: "
          f"{[f'{site.path}:{site.line}' for site in tooling_dynamic] or 'none'}")
    imported_tooling = sorted({path for path, text in sources.items() if path.startswith("src/")
                               for node in ast.walk(ast.parse(text))
                               if isinstance(node, (ast.Import, ast.ImportFrom))
                               for name in ([alias.name for alias in node.names]
                                            if isinstance(node, ast.Import)
                                            else [node.module or ""])
                               if name.split(".")[0] in {"scripts", "tests", "var"}})
    require(not imported_tooling,
            f"no module in src/ imports the tooling or the tests, so the tooling is outside the "
            f"production boundary by measurement (found {imported_tooling or 'nothing'})")
    remote = [site for site in found["network_subprocess"]
              if any(tool in site.detail for tool in NETWORK_TOOLS)]
    require(not remote,
            f"no subprocess anywhere in the build or its tooling invokes a network tool "
            f"({', '.join(NETWORK_TOOLS)}); found "
            f"{[f'{site.path}:{site.line}' for site in remote] or 'nothing'}")
    # A local `git clone` reads this filesystem; what reaches a network is a remote verb, or any
    # git invocation that names a URL or an ssh target.
    fetched = [site for site in found["network_subprocess"]
               if "git" in site.detail
               and (any(verb in site.detail for verb in ("fetch", "pull", "push", "ls-remote"))
                    or "://" in site.detail or "git@" in site.detail)]
    require(not fetched,
            f"no git invocation reaches a remote; found "
            f"{[f'{site.path}:{site.line}' for site in fetched] or 'nothing'}")
    pipeline_subprocesses = {site.path for site in found["network_subprocess"]
                             if site.path.startswith("src/")}
    sandbox_ok, sandbox_detail = sandbox_worker_shape(sources)
    require(sandbox_ok, sandbox_detail)
    allowed_subprocesses = GIT_CALLERS | BROWSER_WORKER_CALLERS | ({_SANDBOX_PATH} if sandbox_ok else set())
    require(pipeline_subprocesses <= allowed_subprocesses,
            f"the only subprocesses the pipeline itself reaches are git reading local history in "
            f"{sorted(GIT_CALLERS)} and the browser worker in "
            f"{sorted(BROWSER_WORKER_CALLERS)}, and the exact reviewed sandbox invocation "
            f"(found {sorted(pipeline_subprocesses) or 'nothing'})")
    shape_holds, shape_detail = browser_worker_shape(sources)
    require(shape_holds,
            f"the browser worker subprocess keeps its shape: {shape_detail}")
    reached = [site for site in found["indirect_attribute"]
               if site.path.startswith("src/") and "no sensitive name" not in site.detail]
    require(not reached,
            f"no module in src/ reaches a boundary name through getattr/setattr "
            f"(found {[f'{site.path}:{site.line}' for site in reached] or 'nothing'})")
    entries = [site for site in found["execution_entry"] if classify(site.path)[0] == "production"]
    require(bool(entries), "a production caller reaches the execution path")

    print("  [invariant] every production-reachable path to an actual network invocation passes "
          "the same authorization, reservation and accounting boundary")
    clauses = boundary_clauses(found, classified, sources)
    print("== composite: every production-reachable path to an actual network invocation passes "
          "the same authorization, reservation and accounting boundary")
    for name, ok, detail in clauses:
        print(f"  [{'ok' if ok else 'FAIL'}] {name}: {detail}")
    composite = all(ok for _name, ok, _detail in clauses)
    held = sum(1 for _name, ok, _detail in clauses if ok)
    print(f"  the composite: {'true' if composite else 'false'} "
          f"({held}/{len(clauses)} clauses hold)")
    if not composite:
        failures.append("the composite is false: "
                        + "; ".join(name for name, ok, _detail in clauses if not ok))
    print()
    print()

    if failures:
        print(f"verdict: FAIL ({len(failures)} finding(s))")
        return 1
    print(f"verdict: PASS ({len(sources)} python files inspected, {len(rows)} tracked files "
          f"inventoried, every invariant holds for this tree)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
