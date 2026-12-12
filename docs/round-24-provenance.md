# round-24-provenance: what this branch guarantees

Cut from 06188d8. Unmerged. Not `refs/heads/round-24`.

Every claim below is held by a test named with it. Nothing here is proved by a live provider
call: no bundle on this branch was produced from one, and the only socket any test opens is a
loopback server the test starts itself.

## Guarantees

1. The header names the tree the gate rows were recorded for, read from the gate rows and not
   from an artifact version. `src/pipe/bundles.py` `_gate_trees` / `_gate_tree_line` render
   `source_tree: <digest> (from the gate rows the bundle carries)`, or
   `<none recorded> (this bundle carries no gate rows)`, or `<conflicting> (...)`. Held by
   `test_the_header_reads_the_tree_from_the_gate_rows`.

2. The gate rows carry the tree the run measured. `src/pipe/runner.py` `_run_tree` computes
   `selfbundle.source_tree(paths.ROOT)["tree_sha256"]`, writes it into every gate row and
   passes it to `bundles.create_bundle`; `bundles.check_evidence` refuses a bundle whose rows
   name another tree. Held by `test_the_gate_rows_name_the_tree_the_gates_ran_on`,
   `test_the_runner_hands_the_bundle_the_tree_the_gates_recorded` and
   `test_a_bundle_claiming_another_tree_is_refused`.

3. The tree is measured at the first gate record and measured again immediately before the
   bundle is created. If the two measurements differ the run is refused with
   `RunRefused: <stage>: the tree changed during the run: the gates ran on <a> and the tree now
   measures <b>`. Without the second measurement the bundle check compares the cached value
   with itself. Held by `test_a_tree_that_changes_during_a_run_refuses_the_bundle`.

4. When the source-tree artifact and the gate rows name different trees, one line names both
   and says which tree the gates ran on:
   `source_tree_gates: the gates ran on <gate trees>; the source-tree artifact names <artifact
   tree>; the gate rows are the tree the evidence came from`. The comparison is between the
   tree values, not between rendered lines. Held by
   `test_a_bundle_whose_artifact_tree_differs_says_which_tree_the_gates_ran_on`.

5. A matching tree hash is not a validation. `gates.assert_live_validation` refuses a
   live-validation claim when any gate row is a stub replay, even when the rows name the
   claimed tree, and refuses for the other reason when the rows name another tree. Held by
   `test_a_live_validation_claim_is_refused_on_replay_only_evidence`.

6. The header's `live_validation` line reports which of five states the gate rows are in, and
   "available" is earned only by positive evidence: every row carries a tool version shaped
   like the battery's version probe (a single-token tool name and a dotted version, as
   `scripts/m1_gates.py` records it: `pytest 9.2.0`, `python 3.10.12`, `ruff 0.17.6`,
   `mypy 2.4.1 (compiled: yes)`), an exit code and a start time. A row whose tool version is
   unrecognised, or that lacks the exit code or the start time, reads
   `live_validation: unknown (unrecognised tool version ...)` and is explicitly not counted as
   validated. Replay rows read `none (replay-only evidence: ...)`; a mix reads
   `partial (<reasons>; none of it is counted as validated)`. A future tool whose name contains
   a space reads unknown, which is the safe direction and is visible in the header rather than
   silent. Held by
   `test_a_tool_version_one_character_off_the_replay_marker_is_not_a_validation`,
   `test_every_tool_version_the_battery_writes_is_recognised`,
   `test_a_multi_word_description_is_not_a_tool_version`,
   `test_a_probe_shaped_tool_version_with_an_exit_code_and_a_start_time_earns_available`,
   `test_a_live_tool_version_without_an_exit_code_is_not_available`,
   `test_a_partial_bundle_reads_as_a_state_and_then_its_reasons` and
   `test_the_header_states_that_replay_evidence_is_not_a_validation`.

7. The golden files stay a format signal: `tests/test_bundles_and_review.py`
   `_format_without_provenance` drops the two provenance lines from both sides of the
   comparison, and those lines are held by the tests above rather than by the goldens. An
   ordinary header line still fails the golden comparison. The two provenance lines are
   asserted on all ten bundles `paperrun.run_paper` produces, not only on requirements, by
   `test_every_stage_bundle_names_the_tree_and_no_bundle_claims_a_validation`.

8. A redirect is refused, not followed, and the refusal is held: `src/pipe/adapters/transport.py`
   `_NoRedirects` raises `RedirectRefused`; `failures.classify` maps it to
   `error_class redirect_refused`, `retry_policy held`, `attempt_status ambiguous`,
   `stage_state waiting_reconciliation`. Held over a loopback socket by
   `test_a_redirect_is_refused_and_its_target_is_never_requested` and
   `test_a_redirect_is_refused_and_the_second_destination_is_never_dialled`, each asserting
   the server's request log holds exactly one request, and by
   `test_a_refused_redirect_is_held_for_reconciliation_not_retried`.

## Not guaranteed

- `source_commit` and `working_tree` in the header: both are implemented now and print on every
  bundle, so what this section said at the time of the round is no longer true. `working_tree`
  prints `<not recorded>` where no source tree artifact was attached, which is a fact about that
  bundle rather than a missing feature.
- A live validation claim of any kind. No bundle on this branch is built from a live provider
  run, and every gate row the tests produce is a stub replay.
- A regenerated golden at the time of this round: nothing under `tests/golden/bundles/` was
  regenerated or hand-edited while the round was open, and the files then printed
  `source_tree: <none recorded>` in a line the code no longer produced. They have since been
  regenerated twice - for the M2 gate rows and for the provider evidence line - and they now carry
  the real tree hash, so the mask that kept that line out of the comparison has nothing left to
  hide. It is not closed by setting `PIPE_ALLOW_LIVE_PROVIDER=1`.
- That the transport binding covers a proxy. `_send` says the check compares the request URL's
  origin, not the socket's destination, so a proxy configured in the environment is outside it.
- That a tree digest identifies a commit. It is the digest of the files on disk under the digest
  definition, so any covered file change, committed or not, changes it.
- That a gate row is evidence of its own execution. A row records a tool version, an exit code and
  a start time; nothing in the row proves the command ran. That is why the replay marker and
  `gates.assert_live_validation` still carry the refusal when a caller appears.

## The live-validation guard has no caller

`gates.assert_live_validation` is called only from tests. No product path makes a
live-validation claim today, so nothing in the pipeline refuses one: the guard is waiting for
the caller that would make the claim, and that caller must call it. This note exists so no
reader takes the guard's presence as a refusal that happens in the pipeline.

## The two redirect tests

`tests/test_m2_step5_transport_boundary.py` and `tests/test_adapters.py` hold the same refusal
over their own loopback servers. The boundary test is the superset: it also checks the
refusal's phase and message. Both are kept deliberately. The note in each file says so.

## Lint

`ruff check src tests scripts` reports no findings. The seven findings the branch inherited from
06188d8 (three import-order, two `zip()` without `strict=`, two unused imports) were cleared
without a change in behaviour; the two `zip()` calls carry `strict=False`, which states the
interpreter's existing default rather than adopting `strict=True`.

## Verifying

    python3 -m pytest tests/test_bundles_and_review.py tests/test_adapters.py \
        tests/test_m2_step5_transport_boundary.py -q
    python3 -m pytest -q
    python3 -m ruff check src tests scripts
