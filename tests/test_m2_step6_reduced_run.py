"""M2 step 6, R4-3: a reduced run carries its record and cannot be mistaken for a full one."""
from __future__ import annotations

import json
from pathlib import Path

from pipe import attempts, budget, db, hashing, policy, projects, prompt, registry, runner

ROOT = Path(__file__).resolve().parents[1]


def _catalog() -> dict:
    return json.loads((ROOT / "fixtures" / "catalog.json").read_text())


def _author_attempt(conn, project):
    return db.q1(
        conn,
        """
        SELECT a.* FROM attempt a JOIN stage s ON s.id = a.stage_id
         WHERE s.project_id = %s AND a.kind = 'author'
         ORDER BY a.started_at DESC LIMIT 1
        """,
        (project["id"],),
    )


def _set_window(conn, tokens: int | None) -> None:
    db.x(conn, "UPDATE model_registry SET context_tokens = %s WHERE provider_id = 'local-stub' "
               "AND model_id = 'stub-author-v1'", (tokens,))


def test_a_reduced_run_is_marked_and_cannot_be_mistaken_for_a_full_one(conn, store, project,
                                                                      tmp_path) -> None:
    stage = projects.stage_row(conn, project["id"], "requirements")
    full_text = prompt.build_author_prompt(conn, store, project=project, stage=stage,
                                           catalog=_catalog(), upstream_versions=[])
    full_hash = hashing.sha256_text(full_text)

    _set_window(conn, 400)  # a budget of 300 tokens: enough for the protected content, not the rest
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path))

    attempt = _author_attempt(conn, project)
    record = attempt["reduction_record"]
    if isinstance(record, str):
        record = json.loads(record)
    assert record is not None, "a reduced run always carries its record"
    assert record["reduced"] is True
    assert attempt["pack_hash"] == record["pack_hash"]
    assert attempt["prompt_hash"] != full_hash, "the reduced prompt is a different input"
    assert record["removed"] or record["summarised"], "the record names what gave way"

    bundle = next(tmp_path.glob("requirements-r1.bundle.txt")).read_text()
    assert "--- context reduction ---" in bundle
    assert "reduced=yes" in bundle
    assert record["pack_hash"][:12] in bundle


def test_a_full_run_says_so_and_carries_no_reduction(conn, store, project, tmp_path) -> None:
    stage = projects.stage_row(conn, project["id"], "requirements")
    full_text = prompt.build_author_prompt(conn, store, project=project, stage=stage,
                                           catalog=_catalog(), upstream_versions=[])
    _set_window(conn, 100000)
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path))

    attempt = _author_attempt(conn, project)
    record = attempt["reduction_record"]
    if isinstance(record, str):
        record = json.loads(record)
    assert record is not None and record["reduced"] is False
    assert attempt["prompt_hash"] == hashing.sha256_text(full_text), "nothing was reduced"
    bundle = next(tmp_path.glob("requirements-r1.bundle.txt")).read_text()
    assert "reduced=no" in bundle
    assert "omitted: the context was reduced" not in bundle


def test_no_window_means_no_budget_and_the_prompt_is_built_whole(conn, store, project,
                                                                tmp_path) -> None:
    _set_window(conn, None)
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path))
    attempt = _author_attempt(conn, project)
    assert attempt["pack_hash"] is None and attempt["reduction_record"] is None


# --- the output budget the runner hands to the execution path (S4, S5, S7) ----------------
#
# Four mutants survived the runner sweep on two lines: the inverted condition and the one-token
# change to the default on the author call, and the same pair on the repair call. Nothing could
# see them, because the stub path answers from a fixture without building a request, so the
# number the runner passes as ``max_output_tokens`` never became an observable. These tests watch
# the boundary the runner owns: they record the arguments of its call into ``execution.run`` and
# assert the exact budget, so each of the four is a failing test rather than an unobserved
# difference. The call is still made for real: the spy hands the same arguments to the same
# function, so what is asserted is what the path used, not a rehearsal of it.

WINDOW = 8192
PINNED_BUDGET = WINDOW - WINDOW // 4  # the window less the answer reserve, 6144
DEFAULT_BUDGET = 1024  # what a pin without a window used to send
DECLARED_ANSWER = 2048  # what fixtures/catalog.json declares for the requirements stage


def _watch_the_call(monkeypatch):
    """Record every call into the execution path, then make the same call it would have made."""
    from pipe import execution

    seen: list[dict] = []
    real = execution.run

    def spy(conn, **kwargs):
        seen.append(kwargs)
        return real(conn, **kwargs)

    monkeypatch.setattr(execution, "run", spy)
    return seen


def _author_calls(seen: list[dict]) -> list[dict]:
    return [call for call in seen if "defects" not in call]


def _repair_calls(seen: list[dict]) -> list[dict]:
    return [call for call in seen if "defects" in call]


def _to_repairing(conn, store, project, tmp_path):
    """A stage that has been reviewed and rejected, which is the state a repair runs in."""
    from pipe import review

    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path))
    stage = projects.stage_row(conn, project["id"], "requirements")
    review.record_review(
        conn, store, stage, verdict="fail",
        defects=[{"id": "D1", "severity": "blocker", "location": "requirements/prd.json",
                  "description": "no deletion story", "required_fix": "add a deletion story"}],
    )
    return projects.stage_row(conn, project["id"], "requirements")


def test_the_reasoning_headroom_is_applied_once_in_the_request() -> None:
    """R9-2 applies the headroom where the request is built. A caller that applies it as well asks
    the provider for the answer twice over, which is the defect this pins."""
    from pipe import prompt

    request = prompt.author_request(prompt_text="x", model_id="openai/gpt-oss-120b",
                                    stage_key="requirements", max_output_tokens=2048)
    assert request.max_output_tokens == 2048 + 333, "the answer plus the headroom, once"
    plain = prompt.author_request(prompt_text="x", model_id="stub-author-v1",
                                  stage_key="requirements", max_output_tokens=2048)
    assert plain.max_output_tokens == 2048, "a model that does not reason is asked for the answer"


def test_the_author_call_asks_for_the_declared_answer_and_not_the_window(conn, store, project,
                                                                        tmp_path, monkeypatch) -> None:
    """R9-9: a window is a cap, not a target. 6144 here is a prompt budget, and asking the provider
    for it as a completion is exactly the defect this replaced."""
    _set_window(conn, WINDOW)
    seen = _watch_the_call(monkeypatch)
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path))

    calls = _author_calls(seen)
    assert len(calls) == 1, "one author call, so the value asserted below is the one that ran"
    assert calls[0]["max_output_tokens"] == DECLARED_ANSWER
    assert calls[0]["max_output_tokens"] != PINNED_BUDGET, (
        "the prompt budget is not the answer budget")


def test_the_author_call_asks_for_the_declared_answer_with_no_window(conn, store, project,
                                                                    tmp_path, monkeypatch) -> None:
    _set_window(conn, None)
    seen = _watch_the_call(monkeypatch)
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path))

    calls = _author_calls(seen)
    assert len(calls) == 1
    assert calls[0]["max_output_tokens"] == DECLARED_ANSWER, (
        "the answer the stage declares does not depend on whether the registry knows a window")


def test_the_repair_call_asks_for_the_declared_answer_and_not_the_window(conn, store, project,
                                                                        tmp_path, monkeypatch) -> None:
    _to_repairing(conn, store, project, tmp_path)
    _set_window(conn, WINDOW)
    seen = _watch_the_call(monkeypatch)
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path))

    calls = _repair_calls(seen)
    assert calls, "the repair call was made"
    assert all(call["max_output_tokens"] == DECLARED_ANSWER for call in calls), (
        "a repair asks for the same declared answer the author stage does")
    assert all(call["max_output_tokens"] != PINNED_BUDGET for call in calls), (
        "and not for what the window could hold")


def test_the_repair_call_asks_for_the_declared_answer_with_no_window(conn, store, project,
                                                                    tmp_path, monkeypatch) -> None:
    _to_repairing(conn, store, project, tmp_path)
    _set_window(conn, None)
    seen = _watch_the_call(monkeypatch)
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path))

    calls = _repair_calls(seen)
    assert calls, "the repair call was made"
    assert all(call["max_output_tokens"] == DECLARED_ANSWER for call in calls), (
        "the declared answer does not depend on the registry knowing a window")


# --- R9-2: the budget a reasoning model is asked for -------------------------------------------
#
# A gpt-oss model spends its thinking out of the completion budget, so a request for a 1024-token
# answer comes back truncated. The caller's number is what it wants to read; the provider's number
# is that plus the headroom the model needs to think, and the model choice is untouched.


def test_a_reasoning_model_is_asked_for_the_callers_budget_plus_its_headroom() -> None:
    # Literal numbers on purpose. Comparing against budget.REASONING_HEADROOM_TOKENS would move the
    # expectation with the value and could never fail; a change to the headroom has to show up here
    # as a failing test and be re-decided.
    assert budget.REASONING_HEADROOM_TOKENS == 333
    assert budget.output_budget("openai/gpt-oss-120b", 1024) == budget.COMPLETION_FLOOR_TOKENS, (
        "1024 plus 333 is 1357, under the 1500 floor")
    assert budget.output_budget("gpt-oss-20b", 512) == budget.COMPLETION_FLOOR_TOKENS
    assert budget.output_budget("stub-author-v1", 1024) == 1024, "a model that does not reason is untouched"
    assert budget.output_budget("openai/gpt-oss-120b", 0) == budget.COMPLETION_FLOOR_TOKENS, (
        "the caller's floor is one token before the headroom is added")


def test_the_request_a_reasoning_model_receives_carries_the_headroom_and_the_same_model() -> None:
    reasoning = prompt.author_request(prompt_text="p", model_id="openai/gpt-oss-120b",
                                      stage_key="requirements", max_output_tokens=1024)
    assert reasoning.max_output_tokens == budget.COMPLETION_FLOOR_TOKENS, (
        "1024 plus the 333 headroom is under the 1500 floor, so the request carries the floor")
    assert reasoning.model_id == "openai/gpt-oss-120b", "the model choice is not changed by the budget"

    plain = prompt.author_request(prompt_text="p", model_id="stub-author-v1",
                                  stage_key="requirements", max_output_tokens=1024)
    assert plain.max_output_tokens == 1024, "a model that does not reason is asked for what was wanted"


def _registered_model(conn, model_id: str) -> None:
    """A registry row for a model the attempt is allowed to name.

    A trigger holds an attempt's model to its provider, so a test that writes a reported reasoning
    count for a real model has to give that model a row and point the attempt at it, exactly as a
    real attempt would be.
    """
    db.x(conn, "INSERT INTO provider (id, name, allowed_data_classes, terms_url, status) "
               "VALUES ('groq', 'Groq', '{synthetic,public}', 'https://example.invalid', 'active') "
               "ON CONFLICT (id) DO NOTHING")
    # the seeded test registry carries this provider disabled, and the trigger refuses an attempt
    # on a disabled one, so it is switched on through the audited path rather than by an UPDATE
    policy.set_provider_status(conn, "groq", "active", owner="owner",
                               reason="a reasoning-headroom test needs an attempt on a real model")
    # the seeded test registry already carries this model, so the row is used rather than added:
    # the natural key is what the trigger reads, and a second insert of it is a conflict
    if db.scalar(conn, "SELECT id FROM model_registry WHERE provider_id = 'groq' AND model_id = %s",
                 (model_id,)) is not None:
        return
    db.x(conn, "INSERT INTO model_registry (id, tier, provider_id, model_id, family, context_tokens, "
               "supports_json_schema, capabilities, enabled, checked_on, terms_reference, "
               "terms_source, terms_checked_on) VALUES (%s, 'T1', 'groq', "
               "%s, 'openai-shape', 32000, true, '{json_schema}', true, '2026-12-08', "
               "'the clause as this test read it', 'https://example.invalid/model-terms', CURRENT_DATE) "
               "ON CONFLICT (id) DO NOTHING", (f"groq-{model_id.replace('/', '-')}", model_id))


def test_a_stage_declares_how_hard_its_pinned_model_thinks(conn, project) -> None:
    """R9-10: the effort is declared per stage, read from the column, and carried on the request."""
    handoff = projects.stage_row(conn, project["id"], "handoff")
    requirements = projects.stage_row(conn, project["id"], "requirements")
    assert runner._answer_effort(conn, handoff, "openai/gpt-oss-120b") == ("low", "low")
    assert runner._answer_effort(conn, requirements, "openai/gpt-oss-120b") == ("medium", "medium"), (
        "a family's default is not the same as a declared value")
    assert runner._answer_effort(conn, handoff, "stub-author-v1") == ("low", None), (
        "the stage's declaration is kept even when the pinned model cannot honour it")
    request = prompt.author_request(prompt_text="p", model_id="openai/gpt-oss-120b",
                                    stage_key="handoff", max_output_tokens=1024,
                                    reasoning_effort="low")
    assert request.reasoning_effort == "low"


def test_the_headroom_is_a_percentile_of_what_calls_reported_or_the_constant(conn, project) -> None:
    """R9-11: an unmeasured headroom names itself as one; a measured one stops being a constant."""
    tokens, basis = runner._reasoning_headroom(conn, stage_id=None, model_id="openai/gpt-oss-120b",
                                               reasoning_effort="medium")
    assert tokens == budget.REASONING_HEADROOM_TOKENS
    assert "no call at" in basis and "not a ceiling" in basis, (
        "a number that comes from somewhere else says where, and what kind of work it measured")

    assert budget.observed_headroom([]) is None, "no measurement is not a zero"
    assert budget.observed_headroom([120]) == 120
    assert budget.observed_headroom(range(1, 101)) == 95, "nearest-rank p95 of 1..100"
    assert budget.output_budget("openai/gpt-oss-120b", 1024, headroom=800) == 1824
    assert budget.output_budget("stub-author-v1", 1024, headroom=800) == 1024, (
        "a model that does not reason is asked for its answer and nothing more")

    stage = projects.stage_row(conn, project["id"], "requirements")
    pin = registry.model_pin(conn, stage["stage_key"], "author")
    attempt, _created = attempts.get_or_create(conn, stage=stage, kind="author", inner_index=0,
                                               pin=pin, prompt_hash="p", input_bundle_hash="b",
                                               input_version_ids=[])
    _registered_model(conn, "openai/gpt-oss-120b")
    db.x(conn, "UPDATE attempt SET reasoning_tokens = 800, provider_id = 'groq', "
               "model_id = 'openai/gpt-oss-120b', reasoning_effort_applied = 'medium' "
               "WHERE id = %s", (attempt["id"],))
    tokens, basis = runner._reasoning_headroom(conn, stage_id=None, model_id="openai/gpt-oss-120b",
                                               reasoning_effort="medium")
    assert tokens == 800, "the one call that reported sets the headroom"
    assert "observed maximum of 1 call" in basis, (
        f"below twenty samples the number is the maximum, and says so: {basis}")


def test_the_headroom_constant_is_the_percentile_of_the_recorded_sample() -> None:
    """The number and its evidence move together or not at all.

    ``fixtures/reasoning-headroom-sample.json`` holds four real calls and the p95 taken from them.
    This test recomputes that percentile from the calls and holds the constant to it, so a reader
    who opens the fixture and a reader who reads the constant cannot find two different numbers,
    and raising the headroom means adding calls rather than editing a figure.
    """
    sample = json.loads((ROOT / "fixtures" / "reasoning-headroom-sample.json").read_text())
    reasoning = [call["reasoning"] for call in sample["calls"]]
    assert len(reasoning) == sample["sample_size"] == 6
    assert budget.observed_headroom(reasoning) == sample["headroom_tokens"] == 333
    assert sample["headroom_tokens"] == budget.REASONING_HEADROOM_TOKENS, (
        "the constant is the sample's percentile, not a number beside it")
    assert "not a ceiling" in sample["caveat"], "the sample says what kind of work it measured"
    assert sample["next"], "and what would replace it"


def test_the_headroom_is_scoped_to_the_model_and_the_effort(conn, project) -> None:
    """A 120b thinking hard and a 20b thinking little are different questions.

    Mixing them makes the most expensive stage set the number every stage pays, so a low-effort pin
    buys no prompt room at all. A pair with no calls of its own does not inherit another pair's
    number either: it falls back to the recorded sample, which says what it is.
    """
    stage = projects.stage_row(conn, project["id"], "requirements")
    pin = registry.model_pin(conn, stage["stage_key"], "author")

    def _reported(model: str, effort: str | None, tokens: int) -> None:
        attempt, _created = attempts.get_or_create(
            conn, stage=stage, kind="author", inner_index=0, pin=pin,
            prompt_hash=f"p-{model}-{effort}", input_bundle_hash=f"b-{model}-{effort}",
            input_version_ids=[])
        _registered_model(conn, model)
        db.x(conn, "UPDATE attempt SET reasoning_tokens = %s, provider_id = 'groq', model_id = %s, "
                   "reasoning_effort_applied = %s WHERE id = %s",
             (tokens, model, effort, attempt["id"]))

    _reported("openai/gpt-oss-120b", "high", 900)
    _reported("openai/gpt-oss-20b", "low", 60)
    big, _basis = runner._reasoning_headroom(conn, stage_id=None, model_id="openai/gpt-oss-120b",
                                             reasoning_effort="high")
    small, _basis = runner._reasoning_headroom(conn, stage_id=None, model_id="openai/gpt-oss-20b",
                                               reasoning_effort="low")
    assert (big, small) == (900, 60), "each pair is measured on its own calls"
    unmeasured, basis = runner._reasoning_headroom(conn, stage_id=None, model_id="openai/gpt-oss-120b",
                                                   reasoning_effort="low")
    assert unmeasured == budget.REASONING_HEADROOM_TOKENS
    assert "no call at openai/gpt-oss-120b at low" in basis, basis


def test_a_declared_effort_the_model_cannot_take_is_recorded_not_dropped(conn, project) -> None:
    """Right not to send it; wrong to lose the fact that the stage asked for it."""
    stage = projects.stage_row(conn, project["id"], "handoff")
    pin = registry.model_pin(conn, stage["stage_key"], "author")
    attempt, _created = attempts.get_or_create(conn, stage=stage, kind="author", inner_index=0,
                                               pin=pin, prompt_hash="p", input_bundle_hash="b",
                                               input_version_ids=[])
    declared, applied = runner._answer_effort(conn, stage, "stub-author-v1")
    runner._record_effort(conn, attempt["id"], declared=declared, applied=applied)
    row = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt["id"],))
    assert (row["reasoning_effort_declared"], row["reasoning_effort_applied"]) == ("low", None), (
        "the attempt says what the stage asked for and what the model could take")


def test_a_stages_own_calls_win_over_the_model_figure_and_the_model_is_the_fallback(
        conn, project) -> None:
    """The spread across shapes is six times over, so a stage is measured on its own work first.

    A stage with no calls of its own falls back to this model at this effort, and the basis string
    says which of the two answered, so a reader can tell a stage's own measurement from a figure
    borrowed from other shapes.
    """
    requirements = projects.stage_row(conn, project["id"], "requirements")
    design = projects.stage_row(conn, project["id"], "design")
    fresh = projects.stage_row(conn, project["id"], "contract_schema")
    pin = registry.model_pin(conn, requirements["stage_key"], "author")
    _registered_model(conn, "openai/gpt-oss-120b")

    def _reported(stage, tokens: int) -> None:
        attempt, _created = attempts.get_or_create(
            conn, stage=stage, kind="author", inner_index=0, pin=pin,
            prompt_hash=f"p-{stage['stage_key']}", input_bundle_hash=f"b-{stage['stage_key']}",
            input_version_ids=[])
        db.x(conn, "UPDATE attempt SET reasoning_tokens = %s, provider_id = 'groq', "
                   "model_id = 'openai/gpt-oss-120b', reasoning_effort_applied = 'medium' "
                   "WHERE id = %s", (tokens, attempt["id"]))

    _reported(requirements, 200)
    _reported(design, 900)

    own, basis = runner._reasoning_headroom(conn, stage_id=requirements["id"],
                                            model_id="openai/gpt-oss-120b",
                                            reasoning_effort="medium")
    assert own == 200, "a stage is measured on its own calls, not on another stage's"
    assert "this stage" in basis, basis
    borrowed, basis = runner._reasoning_headroom(conn, stage_id=fresh["id"],
                                                 model_id="openai/gpt-oss-120b",
                                                 reasoning_effort="medium")
    assert borrowed == 900, "a stage with no calls of its own borrows the model's figure"
    assert "this model at this effort" in basis, basis
