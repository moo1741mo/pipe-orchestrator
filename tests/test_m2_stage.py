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
