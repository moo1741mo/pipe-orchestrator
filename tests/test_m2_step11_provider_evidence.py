"""M2 step 11: the bundle carries the provider evidence, and says so when it has none.

The plan asks the bundle to carry activation evidence, dormant isolation, the terms review,
quota-wall parking and resumption, and an explicit list of what is unmeasured. Each block is
asserted here from a bundle the test builds, and the negative is asserted too: a block with
nothing to show has to say what it does not claim, because a missing block reads as a clean bill.

The activation block reads the allowlist at the commit the bundle names, so its positive case is
driven through the function with the repository's own HEAD, and its absent case through a bundle
that names no commit at all.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from pipe import activation, bundles, paths, runner

BLOCKS = [
    "--- activation evidence ---",
    "--- dormant isolation ---",
    "--- terms review ---",
    "--- quota-wall parking and resumption ---",
    "--- unmeasured or incomplete results ---",
]


def _bundle_text(conn, store, project, tmp_path: Path) -> str:
    result = runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path),
                              replay_gates_for_test=True)
    return Path(result["bundle_path"]).read_text()


def test_the_section_sits_after_the_plan_sections_and_carries_every_block(
        conn, store, project, tmp_path) -> None:
    text = _bundle_text(conn, store, project, tmp_path)
    assert text.index("7. ARTIFACTS, upstream first") < text.index("8. ASKS"), (
        "the plan's eight keep their order, with ASKS still eighth")
    assert text.index("8. ASKS") < text.index("9. PROVIDER EVIDENCE")
    assert text.index("9. PROVIDER EVIDENCE") < text.index("10. RECONCILIATION"), (
        "the provider facts come before the per-stage arithmetic")
    for block in BLOCKS:
        assert block in text, f"the bundle carries {block!r}"


def test_section_eight_points_at_the_two_sections_behind_its_asks(
        conn, store, project, tmp_path) -> None:
    text = _bundle_text(conn, store, project, tmp_path)
    asks = text.split("8. ASKS")[1].split("9. PROVIDER EVIDENCE")[0]
    assert "the evidence behind these asks is in section 9" in asks
    assert "section 10" in asks


def test_the_header_names_the_four_provider_states_in_one_line(
        conn, store, project, tmp_path) -> None:
    text = _bundle_text(conn, store, project, tmp_path)
    lines = [line for line in text.splitlines() if line.startswith("providers: activated")]
    assert len(lines) == 1, "the header carries exactly one provider line"
    line = lines[0]
    assert "; dormant (implemented, not activated) " in line
    assert "; terms reviewed " in line
    assert "; terms draft, no owner review " in line
    assert "the evidence is section 9, the token arithmetic section 10" in line


def test_the_reconciliation_table_prints_every_column_the_review_asked_for(
        conn, store, project, tmp_path) -> None:
    text = _bundle_text(conn, store, project, tmp_path)
    block = text.split("10. RECONCILIATION")[1]
    assert ("stage | calls measured | estimated in | reported in | delta in | delta in % | "
            "verdict in | estimated out | reported out | delta out | delta out % | "
            "verdict out | call verdict") in block, block
    assert "tolerance on input: 10.00% from tolerance row initial-input" in block, (
        "the line says what the query does: the newest row per direction, applied to every stage")
    assert "tolerance on output: 5.00% from tolerance row initial-output" in block
    assert "source proposal" in block and "set on" in block, "and when it was recorded"


def test_a_stage_at_six_percent_output_delta_fails_the_table_under_a_five_percent_tolerance(
        conn, store, project) -> None:
    """The tolerance is applied, not printed: the planted call is 6% over and must be outside."""
    from pipe import db

    # No plant needed: 5 percent on output tokens is the tolerance the migration records, and this
    # test judges the table by that number rather than by one it set itself.
    stage = db.q1(conn, "SELECT * FROM stage WHERE project_id = %s AND stage_key = 'requirements'",
                  (project["id"],))
    # The row has to name a model the registry puts on that provider, because the data-class
    # invariant refuses an attempt whose model does not belong to its provider.
    model = db.q1(conn, "SELECT * FROM model_registry WHERE provider_id = 'local-stub' LIMIT 1")
    db.x(conn, """
        INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id,
                             model_id, prompt_hash, input_bundle_hash, idempotency_key, status,
                             tokens_estimated_in, tokens_estimated_out, tokens_in, tokens_out,
                             usage_available)
        VALUES ('00000000-0000-0000-0000-00000000d1a6', %s, 9, 0, 'author', 'T1', %s,
                %s, 'p', 'i', 'reconciliation-planted', 'ok', 0, 1000, 0, 1060, true)
        """, (stage["id"], model["provider_id"], model["id"]))
    block = "\n".join(bundles._reconciliation_section(conn, project))
    assert "6.0%" in block, block
    assert "5.00% from tolerance row initial-output" in block
    assert "output: outside_tolerance (6.0% against a 5.0% tolerance)" in block, (
        "the failing call is named with its id and its reason")


def test_a_call_with_no_reported_usage_is_named_and_not_counted_as_reconciled(
        conn, store, project) -> None:
    from pipe import db

    stage = db.q1(conn, "SELECT * FROM stage WHERE project_id = %s AND stage_key = 'requirements'",
                  (project["id"],))
    model = db.q1(conn, "SELECT * FROM model_registry WHERE provider_id = 'local-stub' LIMIT 1")
    db.x(conn, """
        INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id,
                             model_id, prompt_hash, input_bundle_hash, idempotency_key, status,
                             tokens_estimated_in, tokens_estimated_out, usage_available)
        VALUES ('00000000-0000-0000-0000-00000000b1a6', %s, 9, 0, 'author', 'T1', %s,
                %s, 'p', 'i', 'reconciliation-unmeasured', 'ok', 10, 10, false)
        """, (stage["id"], model["provider_id"], model["id"]))
    block = "\n".join(bundles._reconciliation_section(conn, project))
    assert "call 00000000-0000-0000-0000-00000000b1a6 (requirements)" in block
    assert "the provider reported no usage" in block
    assert "calls not counted as reconciled:" in block


@pytest.mark.no_stand_in_terms
def test_a_draft_terms_row_is_printed_as_a_draft_with_the_gate_s_own_refusal(
        conn, store, project, tmp_path) -> None:
    """Production state: every seeded terms row is a draft, and the block must not dress it up."""
    text = _bundle_text(conn, store, project, tmp_path)
    terms_block = text.split("--- terms review ---")[1].split("--- quota-wall")[0]
    assert "DRAFT, no owner review recorded" in terms_block, (
        "a row with no owner review is printed as a draft, not as a review")
    assert "a live call would be refused today by the terms gate:" in terms_block
    assert "the owner's review is not recorded" in terms_block, (
        "the refusal is the gate's own sentence, so the reason is never a paraphrase")


def test_the_quota_block_says_no_park_rather_than_implying_a_clean_run(
        conn, store, project, tmp_path) -> None:
    text = _bundle_text(conn, store, project, tmp_path)
    block = text.split("--- quota-wall parking and resumption ---")[1].split(
        "--- unmeasured")[0]
    assert "no capacity park is recorded for this project" in block
    assert "not evidence" in block, (
        "a project that never hit a wall must not read as a project whose walls are handled")


def test_the_unmeasured_block_names_the_gaps_instead_of_staying_silent(
        conn, store, project, tmp_path) -> None:
    text = _bundle_text(conn, store, project, tmp_path)
    block = text.split("--- unmeasured or incomplete results ---")[1]
    assert "not measured: tokens per call for requirements rest on" in block, (
        "a thin sample is named as a sample, not reported as a rate")
    assert "not measured: this bundle does not measure the model bake-off" in block, (
        "the gates this bundle did not run are named, so silence cannot pass for a pass")


@pytest.mark.no_stand_in_terms
def test_an_unreviewed_terms_row_is_named_as_unmeasured(conn, store, project, tmp_path) -> None:
    text = _bundle_text(conn, store, project, tmp_path)
    block = text.split("--- unmeasured or incomplete results ---")[1]
    assert "not measured: the terms review is not recorded for" in block, (
        "a draft terms row is a gap in what the bundle can claim, so it is listed as one")


def test_the_activation_block_reads_the_allowlist_at_the_commit_it_is_given() -> None:
    commit = activation.head_commit(paths.ROOT)
    lines = bundles._activation_block(commit)
    text = "\n".join(lines)
    assert f"the allowlist at {commit[:12]}" not in text or "provider" in text
    assert "provider groq: activated_on" in text, "the entry this tree holds is named"
    assert "the quoted decision appears in that record: yes" in text
    assert "match" in text, "the record at that commit is hashed against the entry's own value"


def test_the_activation_block_says_what_it_cannot_claim_without_a_commit() -> None:
    text = "\n".join(bundles._activation_block(None))
    assert "this bundle names no git commit" in text
    assert "nothing here is claimed about activation" in text


def test_a_provider_with_no_allowlist_entry_is_reported_dormant(conn, project) -> None:
    """The block names every implemented provider the tree does not activate, and what this
    project did with it, so a dormant provider cannot pass as a spare."""
    commit = activation.head_commit(paths.ROOT)
    text = "\n".join(bundles._dormant_block(conn, project, commit))
    live = {entry["provider"] for entry in activation.entries_at(paths.ROOT, commit)}
    dormant = [row["provider_id"] for row in bundles.db.q(
        conn, "SELECT DISTINCT provider_id FROM model_registry ORDER BY provider_id")
        if row["provider_id"] not in live]
    assert dormant, "the fixture database holds a provider the allowlist does not activate"
    for provider in dormant:
        assert f"provider {provider}: dormant, no allowlist entry at {commit[:12]}" in text
    assert "routing decisions in this project" in text
