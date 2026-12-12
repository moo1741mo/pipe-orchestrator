"""The M2 gate stage: the container, its gate set, and the checklist that says what a row owes.

What is checked here is the container, not the gate rows. The eight gates have no recorded result
yet, and these tests do not pretend otherwise: they check that the stage can exist, that the gate
set is a fixture with eight unique blocking ids, that every gate has a checklist item, and that no
item claims to be done without evidence. A checklist item marked done with an empty evidence field
is the shape of a transcription, and that is what this refuses.
"""
from __future__ import annotations

import json

from pipe import db, m2stage, paths


def _fixture(name: str) -> object:
    return json.loads((paths.fixtures_dir() / name).read_text(encoding="utf-8"))


def test_the_stage_can_be_created_and_is_idempotent(conn) -> None:
    m2stage.ensure_stage_def(conn)
    m2stage.ensure_stage_def(conn)
    row = db.q1(conn, "SELECT * FROM stage_def WHERE key = %s", (m2stage.STAGE_KEY,))
    assert row is not None
    assert row["gate_set"] == "M2" and row["needs_approval"] is True
    assert row["approval_role"] == "human_reviewer", (
        "the M2 gate is signed by the reviewer, not by the client and not by the owner")
    assert db.q(conn, "SELECT * FROM stage_def WHERE key = %s", (m2stage.STAGE_KEY,)).__len__() == 1


def test_the_gate_set_is_eight_unique_blocking_gates() -> None:
    payload = m2stage.gate_set()
    gates = payload["gates"]
    assert payload["stage_key"] == m2stage.STAGE_KEY
    ids = [gate["id"] for gate in gates]
    assert len(ids) == len(set(ids)) == 8, ids
    assert all(gate["blocking"] is True for gate in gates), "a gate that cannot block is a note"
    assert all(gate["id"].startswith("M2-") for gate in gates), ids
    assert "M2-QUOTA" in ids and "M2-CANARY" in ids, ids
    assert not any("BAKEOFF" in gate_id for gate_id in ids), (
        "the bake-off is a measurement under the 20-task minimum, not a gate this stage builds")


def test_every_gate_has_a_checklist_item_and_no_item_is_done_without_evidence() -> None:
    gates = m2stage.gate_set()["gates"]
    checklist = _fixture("m2_checklist.json")
    assert isinstance(checklist, list) and checklist
    items = {item["id"]: item for item in checklist}
    missing = [gate["id"] for gate in gates if gate.get("checklist") not in items]
    assert missing == [], f"these gates name no checklist item: {missing}"
    for item in checklist:
        assert item["status"] in ("done", "open", "blocked"), item
        if item["status"] == "done":
            assert item["evidence"].strip(), (
                f"{item['id']} is marked done with no evidence, which is a claim rather than a row")
        if item["status"] != "done":
            assert item["reason"].strip(), f"{item['id']} is not done and does not say what it needs"


def test_the_asks_name_who_has_to_answer_them() -> None:
    asks = _fixture("m2_asks.json")
    assert isinstance(asks, list) and asks
    for ask in asks:
        assert ask.startswith("ASK ") and ("(reviewer)" in ask or "(owner)" in ask), ask


# --- M2-QUOTA: the row, and the negative that turns it red for the reason it exists ------------


def _attempt(conn, project, *, key: str, estimated_in: int, estimated_out: int,
             reported_in: int | None, reported_out: int | None, usage: bool = True) -> str:
    from pipe import projects
    from pipe.ids import stable_id

    stage = projects.stage_row(conn, project["id"], "requirements")
    attempt_id = stable_id("attempt", project["id"], key)
    db.x(conn, """
        INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id,
                             model_id, prompt_hash, input_bundle_hash, idempotency_key, status,
                             tokens_estimated_in, tokens_estimated_out, tokens_in, tokens_out,
                             usage_available)
        VALUES (%s, %s, 1, 0, 'author', 'T1', 'local-stub', 'stub-author-v1', 'p', 'i', %s, 'ok',
                %s, %s, %s, %s, %s)
        ON CONFLICT (id) DO NOTHING
        """, (attempt_id, stage["id"], key, estimated_in, estimated_out,
              reported_in or 0, reported_out or 0, usage))
    return attempt_id


def test_the_quota_row_is_green_when_every_call_is_counted_and_inside_tolerance(conn, project):
    from pipe import m2rows

    _attempt(conn, project, key="quota-green", estimated_in=100, estimated_out=100,
             reported_in=100, reported_out=103)
    row = m2rows.quota_row(conn)
    assert row["gate"] == "M2-QUOTA" and row["status"] == "pass", row["raw_output"]
    assert row["uncounted"] == [] and row["outside_tolerance"] == []
    assert "could not be counted: none" in row["raw_output"]
    assert set(row["tolerance_ids"]) == {"input", "output"}, row["tolerance_ids"]


def test_the_quota_row_goes_red_when_a_call_reports_no_usage(conn, project):
    """The planted negative: the row fails for the reason the gate exists, not for a missing file."""
    from pipe import m2rows

    _attempt(conn, project, key="quota-green", estimated_in=100, estimated_out=100,
             reported_in=100, reported_out=100)
    uncounted = _attempt(conn, project, key="quota-uncounted", estimated_in=100, estimated_out=100,
                         reported_in=None, reported_out=None, usage=False)
    row = m2rows.quota_row(conn)
    assert row["status"] == "fail", row["raw_output"]
    assert row["uncounted"] == [uncounted], row["uncounted"]
    assert any(finding["kind"] == "uncounted_call" and finding["attempt_id"] == uncounted
               for finding in row["findings"]), row["findings"]
    assert f"could not be counted (1): {uncounted}" in row["raw_output"], row["raw_output"]


def test_the_quota_row_goes_red_when_a_call_falls_outside_its_tolerance(conn, project):
    from pipe import m2rows

    outside = _attempt(conn, project, key="quota-outside", estimated_in=100, estimated_out=100,
                       reported_in=100, reported_out=400)
    row = m2rows.quota_row(conn)
    assert row["status"] == "fail", row["raw_output"]
    assert row["outside_tolerance"] == [f"{outside} (output)"], row["outside_tolerance"]
    assert row["uncounted"] == [], "an outside-tolerance call is counted, and judged outside"


def test_the_quota_row_cannot_be_earned_by_an_empty_table(conn):
    from pipe import m2rows

    db.x(conn, "DELETE FROM attempt WHERE tokens_estimated_in IS NOT NULL "
               "OR tokens_estimated_out IS NOT NULL")
    row = m2rows.quota_row(conn)
    assert row["status"] == "fail" and "nothing to reconcile" in row["raw_output"], row["raw_output"]
