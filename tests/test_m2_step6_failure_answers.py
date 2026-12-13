"""M2 step 6: the failure kinds, each with its own answer, each asserted on its own row.

The plan's five rows, the capacity_unknown kind R6-1 added, and the classes R9-3 named: a 413 that
shrinks to the ceiling it measured, a 429 that honours Retry-After, a 401 and a 403 carrying
Cloudflare 1010 as separate client-identity failures, and everything else failing loudly.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import psycopg
import pytest
from psycopg.rows import dict_row

from pipe import adapters, budget, db, failures, paths, projects, runner, state
from pipe import attempts as attempts_mod
from pipe.adapters.base import (
    MalformedResponse,
    Request,
    TransportError,
    TruncatedCompletion,
    WireAnswer,
    http_error,
    provider_error_code,
    retry_after_seconds,
)
from pipe.adapters.transport import FixtureTransport
from pipe.quota import QuotaExhausted

MOMENT = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)

GROQ_CAPTURES = json.loads(
    (Path(__file__).resolve().parents[1] / "fixtures" / "adapters" / "groq-live-captures.json")
    .read_text(encoding="utf-8"))["captures"]

# the body Cloudflare sends with a refused browser signature: HTTP 403, code 1010 inside it
CLOUDFLARE_1010 = json.dumps({"error": [{
    "code": 1010,
    "message": "The owner of this website has banned your access based on your browser's "
               "signature"}]})

REQUEST = Request(
    model_id="test-model-v1",
    system_prompt="You are a stage author. Answer only in the given schema.",
    context='{"prd": "a synthetic requirements document"}',
    response_schema={"type": "object", "properties": {"summary": {"type": "string"}},
                     "required": ["summary"], "additionalProperties": False},
    max_output_tokens=256,
)


def _stage_and_attempt(conn, project) -> tuple[dict, dict]:
    stage = projects.stage_row(conn, project["id"], "requirements")
    db.x(conn, "UPDATE stage SET state = 'authoring' WHERE id = %s", (stage["id"],))
    stage = projects.stage_row(conn, project["id"], "requirements")
    attempt_id = "00000000-0000-0000-0000-00000000a001"
    db.x(conn, """
        INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id,
                             model_id, prompt_hash, input_bundle_hash, idempotency_key, status)
        VALUES (%s, %s, 1, 0, 'author', 'T1', 'local-stub', 'stub-author-v1', 'p', 'i', %s, 'parked')
        """, (attempt_id, stage["id"], attempt_id))
    return stage, db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt_id,))


def test_a_capacity_failure_with_a_known_reset_parks_until_the_reset(conn, project) -> None:
    stage, attempt = _stage_and_attempt(conn, project)
    reset = MOMENT + timedelta(hours=3)
    error = QuotaExhausted("no room", window_kind="day", resets_at=reset)
    answer = failures.classify(error, now=MOMENT)
    assert answer.kind == failures.CAPACITY
    assert answer.retry_at == reset
    outcome = failures.apply(conn, stage=stage, attempt=attempt, answer=answer, now=MOMENT)
    assert outcome["stage"]["state"] == "waiting_capacity"
    assert outcome["stage"]["next_attempt_at"] == reset
    assert outcome["attempt"]["status"] == "parked"
    assert "no capacity until" in outcome["stage"]["waiting_reason"]


def test_a_transport_error_with_no_status_is_ambiguous_not_capacity(conn) -> None:
    answer = failures.classify(TransportError("connection reset"), now=MOMENT)
    assert answer.kind != failures.CAPACITY, "with nothing to wait for it is not a capacity park"
    assert answer.kind == failures.AMBIGUOUS


def test_a_five_hundred_burst_is_a_bounded_retry_then_waiting_provider(conn, project) -> None:
    stage, attempt = _stage_and_attempt(conn, project)
    answer = failures.classify(TransportError("upstream 503", status=503), now=MOMENT)
    assert answer.kind == failures.TRANSIENT
    assert answer.retry_counted is True
    outcome = failures.apply(conn, stage=stage, attempt=attempt, answer=answer, now=MOMENT)
    assert outcome["attempt"]["retry_count"] == 1
    assert outcome["stage"]["next_attempt_at"] is not None

    assert failures.RETRY_BOUND == 3, "three retries after the initial call, not three calls in total"
    for expected in range(2, failures.RETRY_BOUND + 2):
        outcome = failures.apply(conn, stage=outcome["stage"], attempt=outcome["attempt"],
                                 answer=failures.classify(TransportError("upstream 503", status=503),
                                                          now=MOMENT), now=MOMENT)
        assert outcome["attempt"]["retry_count"] == min(expected, failures.RETRY_BOUND)
    assert outcome["stage"]["state"] == "waiting_provider"
    assert "retry bound" in outcome["stage"]["waiting_reason"]


def test_a_timeout_is_ambiguous_and_is_never_retried_blind(conn, project) -> None:
    stage, attempt = _stage_and_attempt(conn, project)
    answer = failures.classify(TransportError("timed out"), now=MOMENT)
    assert answer.kind == failures.AMBIGUOUS
    assert answer.retry_at is None
    outcome = failures.apply(conn, stage=stage, attempt=attempt, answer=answer, now=MOMENT)
    assert outcome["attempt"]["status"] == "ambiguous"
    assert outcome["stage"]["state"] == "waiting_reconciliation"
    assert outcome["stage"]["next_attempt_at"] is None, "nothing is scheduled: a person reconciles"


def test_malformed_output_repairs_twice_and_then_fails_the_stage(conn, project) -> None:
    _, _ = _stage_and_attempt(conn, project)
    first = failures.classify(MalformedResponse("not json"), repairs_used=0)
    assert first.kind == failures.INVALID_OUTPUT and first.repair is True
    assert first.stage_state == "repairing"
    second = failures.classify(MalformedResponse("not json"), repairs_used=1)
    assert second.stage_state == "repairing"
    third = failures.classify(MalformedResponse("not json"), repairs_used=2)
    assert third.repair is False
    assert third.stage_state == "repairing", "past the budget the stage repairs, it does not park"


def test_context_overflow_never_looks_like_a_success(conn) -> None:
    answer = failures.classify(failures.ContextOverflow("protected content did not fit", reduced=False))
    assert answer.kind == failures.CONTEXT_OVERFLOW
    assert answer.stage_state == "", "no legal edge exists from authoring or gating, so the stage stays put"
    assert answer.error_class == "context_overflow"
    reduced = failures.classify(failures.ContextOverflow("reduced", reduced=True))
    assert reduced.reduced is True


def test_every_kind_has_its_own_answer() -> None:
    answers = {
        failures.CAPACITY: failures.classify(QuotaExhausted("x", window_kind="day", resets_at=MOMENT)),
        failures.CAPACITY_UNKNOWN: failures.classify(QuotaExhausted("x", window_kind="day", resets_at=None)),
        failures.TRANSIENT: failures.classify(TransportError("x", status=500)),
        failures.AMBIGUOUS: failures.classify(TransportError("x")),
        failures.INVALID_OUTPUT: failures.classify(MalformedResponse("x")),
        failures.CONTEXT_OVERFLOW: failures.classify(failures.ContextOverflow("x")),
        failures.CLIENT_ERROR: failures.classify(TransportError("x", status=422)),
        failures.REQUEST_TOO_LARGE: failures.classify(
            http_error("groq", WireAnswer(413, json.dumps({"error": {"limit": 4096}})))),
        failures.CLIENT_IDENTITY: failures.classify(
            http_error("groq", WireAnswer(403, CLOUDFLARE_1010))),
        failures.OUTPUT_TRUNCATED: failures.classify(TruncatedCompletion("length")),
        failures.RECONCILIATION_UNMEASURED: failures.classify(
            failures.ReconciliationUnmeasured("the provider reported no usage")),
        failures.EGRESS_REFUSED: failures.classify(
            failures.EgressRefused("evil.example", "not on the confidential allowlist")),
    }
    assert set(answers) == set(failures.KINDS)
    assert len(failures.KINDS) == 12, ("five plan rows, the capacity_unknown kind R6-1 added, the "
                                       "three classes R9-3 named: a request too large, a client "
                                       "identity failure and a client error with no policy, the "
                                       "truncation R9-8 separated from a malformed answer, the hard "
                                       "failure on a call that reported no usage, and a destination "
                                       "refused by the confidential egress allowlist")
    pairs = {(a.stage_state, a.attempt_status, a.error_class) for a in answers.values()}
    assert len(pairs) == 12, ("no two kinds share an answer: capacity is not capacity_unknown, a "
                             "refused request is not an ambiguous timeout, and a 413 that shrinks is "
                             "not a 403 that never will")


def test_a_capacity_refusal_with_no_reset_is_its_own_kind_and_is_never_ambiguous(conn, project) -> None:
    stage, attempt = _stage_and_attempt(conn, project)
    answer = failures.classify(QuotaExhausted("no room", window_kind="day", resets_at=None), now=MOMENT)
    assert answer.kind == failures.CAPACITY_UNKNOWN
    assert answer.kind != failures.AMBIGUOUS, "a refused call did not run, so it is not ambiguous"
    assert answer.retry_at is None, "nothing is scheduled: it holds until a person decides"
    assert answer.error_class == "capacity_unknown"
    outcome = failures.apply(conn, stage=stage, attempt=attempt, answer=answer, now=MOMENT)
    assert outcome["stage"]["state"] == "waiting_capacity"
    assert outcome["stage"]["next_attempt_at"] is None
    assert outcome["attempt"]["status"] == "parked"
    assert "no automatic retry" in outcome["stage"]["waiting_reason"]


@pytest.mark.parametrize("status", [400, 404, 418, 422])
def test_an_unrecognised_client_error_is_recorded_and_parked_not_fatal(conn, project, status) -> None:
    """R9-3: a 4xx the taxonomy has no policy for parks the stage instead of taking the run down.

    Before this, an unrecognised 4xx fell past every branch of classify() and raised
    FailureRefused, which is the one path that ends a run rather than recording a disposition.
    """
    stage, attempt = _stage_and_attempt(conn, project)
    answer = failures.classify(TransportError(f"HTTP {status}", status=status), now=MOMENT)
    assert answer.kind == failures.CLIENT_ERROR, "a 4xx that is not 429 is a client error of its own"
    assert answer.kind != failures.AMBIGUOUS, "the request was refused, so the call did not run"
    assert answer.retry_at is None, "waiting will not make the provider accept the same request"
    assert answer.error_class == f"client_error_{status}", "the status is recorded on the attempt"
    outcome = failures.apply(conn, stage=stage, attempt=attempt, answer=answer, now=MOMENT)
    assert outcome["stage"]["state"] == "waiting_provider"
    assert outcome["stage"]["state"] != "failed", "an unrecognised 4xx does not take the run down"
    assert outcome["stage"]["next_attempt_at"] is None
    assert outcome["attempt"]["status"] == "provider_error"
    assert outcome["attempt"]["error_class"] == f"client_error_{status}"
    assert str(status) in outcome["stage"]["waiting_reason"]


def test_the_client_error_kind_leaves_the_kinds_that_have_their_own_answer_alone() -> None:
    """The catch-all must not swallow the answers that already existed for a status."""
    assert failures.classify(TransportError("x", status=429)).kind == failures.CAPACITY
    assert failures.classify(TransportError("x", status=503)).kind == failures.TRANSIENT
    assert failures.classify(TransportError("x")).kind == failures.AMBIGUOUS


def test_backoff_carries_bounded_jitter_from_an_injectable_source() -> None:
    assert failures.backoff(1, lambda: 0.0) == pytest.approx(1.0), "half of the 2s base"
    assert failures.backoff(1, lambda: 1.0) == pytest.approx(3.0), "one and a half times the base"
    assert failures.backoff(2, lambda: 0.5) == pytest.approx(8.0), "the 8s base at the middle draw"
    for retry in (1, 2, 3, 9):
        base = failures.BACKOFF_SECONDS[min(retry, len(failures.BACKOFF_SECONDS)) - 1]
        for draw in (0.0, 0.25, 0.5, 0.75, 1.0):
            assert 0.5 * base <= failures.backoff(retry, lambda d=draw: d) <= 1.5 * base
    a = failures.classify(TransportError("x", status=503), now=MOMENT, retries_used=0, rng=lambda: 0.0)
    b = failures.classify(TransportError("x", status=503), now=MOMENT, retries_used=0, rng=lambda: 1.0)
    assert a.retry_at != b.retry_at, "the jitter is real, not a fixed delay wearing a new name"


def test_the_repair_budget_is_read_from_the_stage_row_not_from_the_caller(conn, project) -> None:
    stage, attempt = _stage_and_attempt(conn, project)
    db.x(conn, "UPDATE stage SET state = 'gating' WHERE id = %s", (stage["id"],))
    stage = projects.stage_row(conn, project["id"], "requirements")
    for expected in (1, 2):
        outcome = failures.apply(conn, stage=stage, attempt=attempt,
                                 answer=failures.classify(MalformedResponse("bad"), repairs_used=0),
                                 now=MOMENT)
        assert outcome["stage"]["inner_repairs_used"] == expected, "persisted on the stage"
        stage, attempt = outcome["stage"], db.q1(conn, "SELECT * FROM attempt WHERE id = %s",
                                                 (attempt["id"],))
        db.x(conn, "UPDATE attempt SET status = 'parked' WHERE id = %s", (attempt["id"],))
    # a repair round returns the stage to gating before the next attempt fails its schema
    db.x(conn, "UPDATE stage SET state = 'gating' WHERE id = %s", (stage["id"],))
    stage = projects.stage_row(conn, project["id"], "requirements")
    outcome = failures.apply(conn, stage=stage, attempt=attempt,
                             answer=failures.classify(MalformedResponse("bad"), repairs_used=0),
                             now=MOMENT)
    assert outcome["stage"]["inner_repairs_used"] == 2, "the third repair is refused"
    assert outcome["stage"]["state"] == "repairing", "past the budget the stage repairs"
    assert "budget is spent" in outcome["stage"]["waiting_reason"]


def test_an_error_outside_the_taxonomy_is_refused_rather_than_guessed(conn) -> None:
    with pytest.raises(failures.FailureRefused, match="no place in the taxonomy"):
        failures.classify(ValueError("something else"))


# R7-1: a failed execution is evidence about an attempt, not a terminal decision about the stage.

def test_malformed_output_never_moves_a_gating_stage_to_failed(conn, project) -> None:
    stage, attempt = _stage_and_attempt(conn, project)
    db.x(conn, "UPDATE stage SET state = 'gating' WHERE id = %s", (stage["id"],))
    stage = projects.stage_row(conn, project["id"], "requirements")
    outcome = failures.apply(conn, stage=stage, attempt=attempt,
                             answer=failures.classify(MalformedResponse("bad"), repairs_used=0),
                             now=MOMENT)
    assert outcome["stage"]["state"] == "repairing", "the stage repairs, it does not fail"
    assert outcome["stage"]["state"] != "failed"
    assert outcome["attempt"]["status"] == "invalid_output"
    assert outcome["attempt"]["error_class"] == "output_invalid"
    assert outcome["stage"]["waiting_reason"], "the stage records why it moved"


def test_malformed_output_does_not_move_an_authoring_stage_to_failed_either(conn, project) -> None:
    stage, attempt = _stage_and_attempt(conn, project)
    assert stage["state"] == "authoring"
    outcome = failures.apply(conn, stage=stage, attempt=attempt,
                             answer=failures.classify(MalformedResponse("bad"), repairs_used=0),
                             now=MOMENT)
    assert outcome["stage"]["state"] == "authoring", "no illegal edge was taken and nothing was invented"
    assert "next legal move" in outcome["stage"]["waiting_reason"], "and the disposition is recorded"
    assert outcome["attempt"]["status"] == "invalid_output"


def test_context_overflow_never_moves_a_stage_to_failed(conn, project) -> None:
    stage, attempt = _stage_and_attempt(conn, project)
    outcome = failures.apply(conn, stage=stage, attempt=attempt,
                             answer=failures.classify(failures.ContextOverflow("did not fit")),
                             now=MOMENT)
    assert outcome["stage"]["state"] == "authoring"
    assert outcome["stage"]["state"] != "failed"
    assert outcome["attempt"]["status"] == "context_overflow"
    assert outcome["attempt"]["error_class"] == "context_overflow"
    assert outcome["stage"]["waiting_reason"]


def test_recovery_is_still_possible_after_an_exhausted_repair_budget(conn, project) -> None:
    stage, attempt = _stage_and_attempt(conn, project)
    db.x(conn, "UPDATE stage SET state = 'gating' WHERE id = %s", (stage["id"],))
    stage = projects.stage_row(conn, project["id"], "requirements")
    db.x(conn, "UPDATE stage SET inner_repairs_used = %s WHERE id = %s",
         (failures.REPAIRS_ALLOWED, stage["id"]))
    stage = projects.stage_row(conn, project["id"], "requirements")
    outcome = failures.apply(conn, stage=stage, attempt=attempt,
                             answer=failures.classify(MalformedResponse("bad"), repairs_used=0),
                             now=MOMENT)
    assert outcome["stage"]["inner_repairs_used"] == failures.REPAIRS_ALLOWED, "no budget reset"
    assert outcome["stage"]["state"] == "repairing"
    moved = state.transition(conn, outcome["stage"], "gating", actor="orchestrator",
                             reason="the stage repaired and came back to its gates")
    assert moved["state"] == "gating", "the stage is not stuck: the existing recovery still runs"


def test_exhaustion_hands_the_decision_to_the_existing_escalation(conn, project) -> None:
    stage, _ = _stage_and_attempt(conn, project)
    db.x(conn, "UPDATE stage SET outer_round = (SELECT max_outer_rounds + 1 FROM stage_def d "
               "WHERE d.key = stage.stage_key) WHERE id = %s", (stage["id"],))
    db.x(conn, "UPDATE stage SET state = 'repairing' WHERE id = %s", (stage["id"],))
    stage = projects.stage_row(conn, project["id"], "requirements")
    disposition = failures.exhaustion_disposition(stage)
    assert disposition["next_legal"] == "escalated"
    assert "human_takeover" in disposition["reason"], "a round-four failure ends in human takeover"
    fresh = dict(stage, outer_round=1, max_outer_rounds=4)
    assert failures.exhaustion_disposition(fresh)["next_legal"] == "repairing"


def test_no_failed_edge_was_added_to_the_state_machine() -> None:
    assert "failed" not in state.ALLOWED["authoring"]
    assert "failed" not in state.ALLOWED["gating"]
    assert "failed" not in state.ALLOWED["repairing"]
    assert "failed" not in state.ALLOWED["authoring"] | state.ALLOWED["gating"]
    assert "failed" in state.ALLOWED["in_review"], "the one accepted edge is unchanged"


# Ruling item 5: the persisted retry state is a fact, and a caller cannot talk past it.

def test_a_retry_cannot_run_before_the_time_it_was_scheduled_for(conn, project) -> None:
    stage, attempt = _stage_and_attempt(conn, project)
    reset = MOMENT + timedelta(hours=3)
    outcome = failures.apply(conn, stage=stage, attempt=attempt,
                             answer=failures.classify(
                                 QuotaExhausted("no room", window_kind="day", resets_at=reset),
                                 now=MOMENT), now=MOMENT)
    with pytest.raises(failures.RetryNotDue, match="not before"):
        failures.require_retry_ready(outcome["stage"], now=MOMENT + timedelta(hours=1))
    failures.require_retry_ready(outcome["stage"], now=reset)
    failures.require_retry_ready(outcome["stage"], now=reset + timedelta(seconds=1))


def test_a_hold_with_no_automatic_retry_refuses_a_retry_at_any_time(conn, project) -> None:
    stage, attempt = _stage_and_attempt(conn, project)
    outcome = failures.apply(conn, stage=stage, attempt=attempt,
                             answer=failures.classify(
                                 QuotaExhausted("no room", window_kind="day", resets_at=None),
                                 now=MOMENT), now=MOMENT)
    with pytest.raises(failures.RetryNotDue, match="no automatic retry"):
        failures.require_retry_ready(outcome["stage"], now=MOMENT + timedelta(days=30))


def test_the_retry_count_is_persisted_and_cannot_go_negative(conn, project) -> None:
    stage, attempt = _stage_and_attempt(conn, project)
    for expected in (1, 2):
        outcome = failures.apply(conn, stage=stage, attempt=attempt,
                                 answer=failures.classify(TransportError("503", status=503),
                                                          now=MOMENT), now=MOMENT)
        assert outcome["attempt"]["retry_count"] == expected, "incremented transactionally on the row"
        stage, attempt = outcome["stage"], db.q1(conn, "SELECT * FROM attempt WHERE id = %s",
                                                 (attempt["id"],))
    # a restart is a new connection: the count is read back, not held in memory
    with psycopg.connect(conn.info.dsn, row_factory=dict_row) as fresh:
        db.configure(fresh)
        assert db.q1(fresh, "SELECT retry_count FROM attempt WHERE id = %s",
                     (attempt["id"],))["retry_count"] == 2
        with pytest.raises(psycopg.errors.CheckViolation):
            db.x(fresh, "UPDATE attempt SET retry_count = -1 WHERE id = %s", (attempt["id"],))


# --- R9-3: the 4xx classes the review named, each with the policy it requires -------------------
#
# The taxonomy this replaces mapped every 4xx to one parked disposition. That is wrong in the one
# place this project has already been: Cloudflare 1010 arrives as a 403 whose body carries code
# 1010, and calling that an auth failure sends the next engineer to the vault for a key that is
# fine. A 413 is a size the provider measured, a 429 names when its window reopens, and a 401 is a
# credential. Each gets its own class and its own answer.


def test_a_413_is_shrunk_to_the_ceiling_it_names_and_retried_once(conn, project) -> None:
    stage, attempt = _stage_and_attempt(conn, project)
    error = http_error("groq", WireAnswer(413, json.dumps({"error": {"message": "too large",
                                                                    "limit": 4096}})))
    answer = failures.classify(error, now=MOMENT)
    assert answer.kind == failures.REQUEST_TOO_LARGE
    assert answer.shrink_to == 4096, "the ceiling is the number the provider measured"
    assert answer.retry_at == MOMENT, "the retry is due now, not after a jittered wait"
    assert answer.retry_counted is True
    outcome = failures.apply(conn, stage=stage, attempt=attempt, answer=answer, now=MOMENT)
    assert outcome["attempt"]["retry_count"] == 1
    assert outcome["stage"]["next_attempt_at"] == MOMENT
    assert "4096" in outcome["stage"]["waiting_reason"]


def test_a_second_413_after_the_shrink_does_not_shrink_again() -> None:
    error = http_error("groq", WireAnswer(413, json.dumps({"error": {"limit": 4096}})))
    answer = failures.classify(error, now=MOMENT, retries_used=1)
    assert answer.kind == failures.CLIENT_ERROR
    assert answer.retry_at is None, "one shrink, one retry: not a loop that shrinks forever"
    assert "not retried blind" in answer.reason


def test_a_413_that_names_no_ceiling_is_not_shrunk_on_a_guess() -> None:
    answer = failures.classify(TransportError("HTTP 413", status=413), now=MOMENT)
    assert answer.kind == failures.CLIENT_ERROR
    assert answer.shrink_to is None
    assert answer.retry_at is None


def test_a_401_is_a_client_identity_failure_that_names_the_credential() -> None:
    answer = failures.classify(TransportError("HTTP 401", status=401), now=MOMENT)
    assert answer.kind == failures.CLIENT_IDENTITY
    assert answer.error_class == "client_identity_401"
    assert answer.retry_at is None, "the same request will be refused the same way"
    assert "Authorization" in answer.reason
    assert "no fallback" in answer.reason


def test_the_403_this_project_hit_is_its_own_class_and_is_not_a_credential_problem() -> None:
    answer = failures.classify(http_error("groq", WireAnswer(403, CLOUDFLARE_1010)), now=MOMENT)
    assert answer.kind == failures.CLIENT_IDENTITY
    assert answer.error_class == "client_identity_cloudflare_1010"
    assert "User-Agent" in answer.reason
    assert "not a credential problem" in answer.reason
    assert answer.retry_at is None


def test_a_403_without_the_cloudflare_code_is_not_promoted_to_client_identity() -> None:
    plain = failures.classify(http_error("groq", WireAnswer(403, '{"error": {"message": "no"}}')),
                              now=MOMENT)
    identity = failures.classify(http_error("groq", WireAnswer(403, CLOUDFLARE_1010)), now=MOMENT)
    assert plain.kind == failures.CLIENT_ERROR
    assert plain.kind != identity.kind, "the code in the body is the only thing separating them"


def test_a_429_honours_retry_after_as_the_time_the_window_reopens() -> None:
    answer = failures.classify(http_error("groq", WireAnswer(429, "{}", {"Retry-After": "30"})),
                               now=MOMENT)
    assert answer.kind == failures.CAPACITY
    assert answer.retry_at == MOMENT + timedelta(seconds=30)
    assert "Retry-After" in answer.reason


def test_a_429_with_no_retry_after_does_not_invent_a_wait() -> None:
    answer = failures.classify(http_error("groq", WireAnswer(429, "{}")), now=MOMENT)
    assert answer.kind == failures.CAPACITY
    assert answer.retry_at is None
    assert "no automatic retry" in answer.reason


def test_a_timeout_gets_a_retry_only_when_the_call_provably_never_left() -> None:
    connect = failures.classify(TransportError("unreachable", phase="connect"), now=MOMENT,
                                rng=lambda: 0.5)
    read = failures.classify(TransportError("sent, no answer", phase="read"), now=MOMENT)
    assert connect.kind == failures.TRANSIENT, "nothing was sent, so a retry cannot spend twice"
    assert connect.retry_counted is True
    assert connect.retry_at is not None
    assert read.kind == failures.AMBIGUOUS, "the call may have run, so it is reconciled"
    assert read.retry_at is None
    unknown = failures.classify(TransportError("reset mid-send", phase="unknown"), now=MOMENT)
    assert unknown.kind == failures.AMBIGUOUS, "what the code cannot prove stays ambiguous"


def test_the_provider_error_code_is_read_from_the_shapes_providers_send() -> None:
    assert provider_error_code(CLOUDFLARE_1010) == 1010
    assert provider_error_code('{"error": {"code": "invalid_request_error"}}') == "invalid_request_error"
    assert provider_error_code('{"code": 429}') == 429
    assert provider_error_code("<html>not json</html>") is None
    assert provider_error_code("") is None


def test_retry_after_is_read_as_seconds_or_as_an_http_date() -> None:
    assert retry_after_seconds("30") == 30.0
    assert retry_after_seconds("0") == 0.0
    assert retry_after_seconds(None) is None
    assert retry_after_seconds("soon") is None
    when = datetime.now(timezone.utc) + timedelta(seconds=120)
    parsed = retry_after_seconds(when.strftime("%a, %d %b %Y %H:%M:%S GMT"))
    assert parsed is not None
    assert 100 < parsed <= 121


def test_the_cloudflare_403_reaches_the_taxonomy_through_the_real_adapter() -> None:
    """The defect path end to end: the adapter keeps the code, the taxonomy sees the class."""
    adapter = adapters.build("groq")
    url = adapter.prepare(REQUEST).url
    adapter.transport = FixtureTransport({url: (403, CLOUDFLARE_1010)})
    with pytest.raises(TransportError) as raised:
        adapter.call(REQUEST)
    assert raised.value.status == 403
    assert str(raised.value.provider_code) == "1010", "the code survives the adapter"
    answer = failures.classify(raised.value, now=MOMENT)
    assert answer.kind == failures.CLIENT_IDENTITY
    assert answer.error_class == "client_identity_cloudflare_1010"



# --- R9-8: a completion cut at the budget is its own class and spends no repair ------------------


def test_a_truncated_completion_is_not_a_format_failure_and_spends_no_repair() -> None:
    answer = failures.classify(TruncatedCompletion("length"), repairs_used=0)
    assert answer.kind == failures.OUTPUT_TRUNCATED
    assert answer.repair is False, "a repair call would be cut at the same budget"
    assert answer.retry_policy == "held"
    assert "length" in answer.reason



def test_an_overflow_from_a_shrunk_prompt_names_the_answer_budget_as_its_cause() -> None:
    """R9-9: a prompt made small by a provider ceiling fails as a budget problem, and the reason
    has to say so or the next reader is sent to the context ladder, which has already done all it
    can."""
    overflow = failures.ContextOverflow("the context does not fit even after the ladder",
                                        reduced=True, protected_keys=["P0-1"],
                                        protected_tokens=4000, budget=900)
    shrink = runner.Shrink(budget=900, ceiling=8000, answer=2048, headroom=3000)
    caused = runner._overflow_caused_by_the_answer_budget(overflow, shrink)
    assert caused is not overflow
    assert "2048-token answer" in caused.reason
    assert "8000-token request budget" in caused.reason, (
        "the number is what the whole request had to fit, which is a request budget whether the "
        "provider measured it as a per-request ceiling or as a per-minute window")
    assert "answer budget is the number to bring down" in caused.reason
    assert caused.protected_keys == ["P0-1"] and caused.budget == 900, (
        "the structured fields survive the re-raise")
    assert runner._overflow_caused_by_the_answer_budget(overflow, None) is overflow, (
        "without a ceiling the ladder's refusal stands exactly as it is")

# --- R9-9: the answer budget belongs to the stage, and the window only caps it -------------------


def test_the_answer_budget_is_the_stages_declaration_and_never_the_window(conn, project) -> None:
    stage = projects.stage_row(conn, project["id"], "requirements")
    assert runner._answer_budget(conn, stage) == 14000, (
        "the catalog declares 14000 for this stage: the free route reasons inside the same "
        "completion budget, so a 2048-token ask came back with an empty answer (record 15)")
    db.x(conn, "UPDATE stage_def SET answer_tokens = NULL WHERE key = 'requirements'")
    assert runner._answer_budget(conn, stage) == 1024, (
        "a stage that declares nothing gets the smallest sensible answer, never the window")
    db.x(conn, "UPDATE stage_def SET answer_tokens = 2048 WHERE key = 'requirements'")


def test_every_catalog_stage_declares_an_answer_that_fits_the_free_tier_ceiling() -> None:
    """The real constraint, made checkable: a provider ceiling covers the prompt and the completion
    together, so a stage whose declared answer plus headroom leaves nothing for the prompt cannot
    run on an 8000-token free-tier request at all."""
    catalog = json.loads((paths.fixtures_dir() / "catalog.json").read_text())
    registry = json.loads((paths.fixtures_dir() / "registry.json").read_text())
    # The ceiling belongs to the provider the stages are pinned to, not to a number chosen here:
    # Groq's free tier caps a request at 8,000 tokens, the free endpoint this tree runs on now
    # publishes 524,288 completion tokens, and the check is the same either way.
    # The catalog's answer budget is what an author call asks for, so it is the author pin that is
    # held to the ceiling. The critic is pinned to a different family on purpose (a trigger enforces
    # it) and is not asked for a stage-sized answer.
    pinned = {pins["author"]["model_id"] for pins in registry["stage_pins"].values()}
    assert len(pinned) == 1, sorted(pinned)
    pinned_id = sorted(pinned)[0]
    model = next(row for row in registry["models"] if row["id"] == pinned_id)
    ceiling = budget.request_ceiling(model["model_id"])
    assert ceiling, f"no published request ceiling for {model['model_id']}"
    for stage in catalog["stages"]:
        answer = stage.get("answer_tokens")
        assert answer, f"{stage['key']} declares no answer budget"
        ask = budget.output_budget(model["model_id"], answer)
        assert budget.prompt_allowance(ceiling, ask) > 0, (
            f"{stage['key']} declares a {answer}-token answer, which cannot fit a "
            f"{ceiling}-token request once the reasoning headroom is counted")

# --- R9-7: the retry policy is a recorded decision, and the ceiling has a consumer ---------------


def test_the_retry_policy_is_written_on_the_stage_and_the_attempt(conn, project) -> None:
    stage, attempt = _stage_and_attempt(conn, project)
    answer = failures.classify(TransportError("HTTP 401", status=401), now=MOMENT)
    outcome = failures.apply(conn, stage=stage, attempt=attempt, answer=answer, now=MOMENT)
    assert outcome["stage"]["retry_policy"] == "held"
    assert outcome["attempt"]["retry_policy"] == "held"
    with pytest.raises(failures.RetryNotDue):
        failures.require_retry_ready(outcome["stage"], now=MOMENT + timedelta(days=1))


def test_a_held_stage_is_not_retryable_however_its_reason_is_worded(conn, project) -> None:
    """The gate reads the column. A 401, a 403 with 1010, a 413 with no ceiling and an unknown 4xx
    all say "held" without sharing a phrase, which is why the phrase was the wrong thing to read."""
    stage, _attempt = _stage_and_attempt(conn, project)
    db.x(conn, "UPDATE stage SET retry_policy = 'held', "
               "waiting_reason = 'the provider refused the credential', next_attempt_at = NULL "
               "WHERE id = %s", (stage["id"],))
    held = projects.stage_row(conn, project["id"], "requirements")
    with pytest.raises(failures.RetryNotDue):
        failures.require_retry_ready(held, now=MOMENT)

    db.x(conn, "UPDATE stage SET retry_policy = 'scheduled' WHERE id = %s", (stage["id"],))
    scheduled = projects.stage_row(conn, project["id"], "requirements")
    failures.require_retry_ready(scheduled, now=MOMENT)


def _window_body(*, requested: int = 10888, tier: str = "on_demand") -> str:
    """The captured 413 with the two numbers the provider varies between calls."""
    body = GROQ_CAPTURES["request_too_large"]["body"]
    body = body.replace("Requested 10888", f"Requested {requested}")
    return body.replace("service tier `on_demand`", f"service tier `{tier}`")


def _window_attempt(conn, project, suffix: str = "00a001") -> tuple[dict, dict]:
    """A stage and an attempt pinned to the model the capture came from."""
    _groq_rows(conn)
    stage = projects.stage_row(conn, project["id"], "requirements")
    db.x(conn, "UPDATE stage SET state = 'authoring' WHERE id = %s", (stage["id"],))
    stage = projects.stage_row(conn, project["id"], "requirements")
    attempt_id = f"00000000-0000-0000-0000-000000{suffix}"
    db.x(conn, """
        INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id,
                             model_id, pinned_model_id, pinned_provider_id, prompt_hash,
                             input_bundle_hash, idempotency_key, status)
        VALUES (%s, %s, 1, 0, 'author', 'T1', 'groq', 'openai/gpt-oss-120b',
                'openai/gpt-oss-120b', 'groq', 'p', 'i', %s, 'parked')
        """, (attempt_id, stage["id"], attempt_id))
    return stage, db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt_id,))


def _refuse_on_the_window(conn, stage, attempt, *, requested: int = 10888,
                          tier: str = "on_demand", retries_used: int = 0):
    held = GROQ_CAPTURES["request_too_large"]
    error = http_error("groq", WireAnswer(413, _window_body(requested=requested, tier=tier),
                                         dict(held["headers"])))
    answer = failures.classify(error, now=MOMENT, retries_used=retries_used)
    return answer, failures.apply(conn, stage=stage, attempt=attempt, answer=answer, now=MOMENT)


def test_the_window_is_recorded_against_its_model_and_service_tier(conn, project) -> None:
    """A per-minute budget belongs to a model on a tier, so that is the key it is stored under."""
    stage, attempt = _window_attempt(conn, project)
    _refuse_on_the_window(conn, stage, attempt)
    rows = db.q(conn, "SELECT * FROM provider_window ORDER BY service_tier")
    assert len(rows) == 1
    assert rows[0]["model_id"] == "openai/gpt-oss-120b"
    assert rows[0]["provider_id"] == "groq"
    assert rows[0]["service_tier"] == "on_demand"
    assert rows[0]["window_kind"] == "tokens_per_minute"
    assert rows[0]["limit_units"] == 8000, "the window's budget, not the request that hit it"
    assert rows[0]["requested_units"] == 10888
    assert int(rows[0]["retry_after_seconds"]) == 22, "how long the window lasts is stored beside it"
    assert str(rows[0]["observed_attempt_id"]) == str(attempt["id"])

    # the same model on another tier is another window, with its own budget
    stage2, attempt2 = _window_attempt(conn, project, suffix="00a002")
    _refuse_on_the_window(conn, stage2, attempt2, requested=9000, tier="flex")
    rows = db.q(conn, "SELECT * FROM provider_window ORDER BY service_tier")
    assert [r["service_tier"] for r in rows] == ["flex", "on_demand"], (
        "one model, two tiers, two windows: a refusal on one says nothing about the other")
    assert rows[0]["limit_units"] == 8000

    # a second refusal on the same key updates the measurement instead of appending a row
    _refuse_on_the_window(conn, stage2, attempt2, requested=12000, tier="on_demand")
    rows = db.q(conn, "SELECT * FROM provider_window WHERE service_tier = 'on_demand'")
    assert len(rows) == 1, "the key holds one current measurement"
    assert rows[0]["requested_units"] == 12000
    assert str(rows[0]["observed_attempt_id"]) == str(attempt2["id"])


def test_a_window_older_than_the_bound_does_not_decide_anything(conn, project) -> None:
    """A months-old number describes a budget that may not exist; the bound says so out loud."""
    stage, attempt = _window_attempt(conn, project)
    _refuse_on_the_window(conn, stage, attempt)
    limit, basis = failures._request_budget(conn, attempt)
    assert limit == 8000 and "minute window" in basis, "a fresh measurement is the control"
    db.x(conn, "UPDATE provider_window SET measured_at = now() - make_interval(days => %s)",
         (failures.WINDOW_MEASURED_MAX_AGE_DAYS + 1,))
    limit, basis = failures._request_budget(conn, attempt)
    assert limit == 8000 and "per-request ceiling a 413 measured" in basis, (
        "an expired window stops being the control and the 413's ceiling is the fallback")
    assert failures.WINDOW_MEASURED_MAX_AGE_DAYS == 30, "a source literal with a test"

    # with neither a fresh window nor a ceiling, nothing is assumed
    db.x(conn, "DELETE FROM provider_window")
    db.x(conn, "UPDATE attempt SET shrink_to = NULL, error_class = NULL WHERE id = %s",
         (attempt["id"],))
    limit, basis = failures._request_budget(conn, attempt)
    assert limit is None and basis == "", "neither number exists, so the caller holds"


def test_an_accepted_call_above_the_stored_limit_supersedes_the_window(conn, project) -> None:
    """The provider accepting a bigger request than the stored budget is a free lower bound on it."""
    stage, attempt = _window_attempt(conn, project)
    _refuse_on_the_window(conn, stage, attempt)
    row = db.q1(conn, "SELECT * FROM provider_window")
    assert row["limit_units"] == 8000 and row["basis"] == "refusal"
    db.x(conn, "UPDATE attempt SET tokens_in = 6000, tokens_out = 3000 WHERE id = %s",
         (attempt["id"],))
    attempts_mod.finish(conn, attempt["id"], status="ok", tokens_in=6000, tokens_out=3000,
                        serving_model_id="openai/gpt-oss-120b", serving_provider_id="groq",
                        serving_transport="stub")
    row = db.q1(conn, "SELECT * FROM provider_window")
    assert row["limit_units"] == 9000, "the accepted call proved the limit is at least 9000"
    assert row["basis"] == "accepted_call", "and the row says how the number was learned"


def test_a_call_under_the_stored_limit_leaves_the_window_alone(conn, project) -> None:
    stage, attempt = _window_attempt(conn, project)
    _refuse_on_the_window(conn, stage, attempt)
    attempts_mod.finish(conn, attempt["id"], status="ok", tokens_in=900, tokens_out=120,
                        serving_model_id="openai/gpt-oss-120b", serving_provider_id="groq",
                        serving_transport="stub")
    row = db.q1(conn, "SELECT * FROM provider_window")
    assert row["limit_units"] == 8000, "a call inside the window says nothing new about the window"
    assert row["basis"] == "refusal"


def test_a_refusal_at_or_under_the_stored_limit_is_contention_not_a_moved_limit(conn, project) -> None:
    """The minute is shared with other traffic on the same account; the budget itself has not moved."""
    stage, attempt = _window_attempt(conn, project)
    _refuse_on_the_window(conn, stage, attempt)
    stage, attempt2 = _window_attempt(conn, project, suffix="00a003")
    _refuse_on_the_window(conn, stage, attempt2, requested=6000)
    row = db.q1(conn, "SELECT * FROM provider_window WHERE service_tier = 'on_demand'")
    assert row["limit_units"] == 8000, "a request under the budget does not raise or lower it"
    assert row["contention_count"] == 1, "the contention is counted instead of guessed at"


def test_the_wait_and_what_came_of_it_are_written_on_the_attempt(conn, project) -> None:
    stage, attempt = _window_attempt(conn, project)
    _answer, outcome = _refuse_on_the_window(conn, stage, attempt)
    assert outcome["attempt"]["provider_service_tier"] == "on_demand"
    assert float(outcome["attempt"]["waited_seconds"]) == 22.0, "the wait it will honour is recorded"
    assert outcome["attempt"]["wait_outcome"] == "pending", "nothing has come of it yet"
    assert outcome["attempt"]["retry_count"] == 1, "one retry after one named wait"
    assert outcome["stage"]["state"] == "waiting_capacity"
    assert outcome["stage"]["next_attempt_at"] == MOMENT + timedelta(seconds=22)

    # the retry that waited comes back with an answer, and the row says what the wait bought
    attempts_mod.finish(conn, attempt["id"], status="ok", tokens_in=900, tokens_out=120,
                        serving_model_id="openai/gpt-oss-120b", serving_provider_id="groq",
                        serving_transport="stub")
    done = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt["id"],))
    assert done["wait_outcome"] == "accepted"
    assert float(done["waited_seconds"]) == 22.0, "the wait stays on the record, it is not erased"


def test_a_second_refusal_by_the_same_window_records_that_the_wait_did_not_clear_it(
        conn, project) -> None:
    stage, attempt = _window_attempt(conn, project)
    _refuse_on_the_window(conn, stage, attempt)
    stage = projects.stage_row(conn, project["id"], "requirements")
    attempt = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt["id"],))
    _answer, outcome = _refuse_on_the_window(conn, stage, attempt, retries_used=1)
    assert float(outcome["attempt"]["waited_seconds"]) == 44.0, "both waits are on the row"
    assert outcome["attempt"]["wait_outcome"] == "refused_again"
    assert outcome["attempt"]["retry_policy"] == "held"
    assert outcome["stage"]["next_attempt_at"] is None, "nothing waits a third time on a guess"


def _record_ceiling(conn, attempt, ceiling: int, model_id: str) -> None:
    db.x(conn, "UPDATE attempt SET shrink_to = %s, error_class = 'request_too_large', "
               "model_id = %s, status = 'provider_error', finished_at = now() WHERE id = %s",
         (ceiling, model_id, attempt["id"]))


def test_the_answer_budget_and_the_prompt_budget_are_two_numbers() -> None:
    """The numbers the mentor worked out: a ceiling of 8000 with a 1024-token answer."""
    reasoning = budget.output_budget("openai/gpt-oss-120b", 1024)
    plain = budget.output_budget("stub-author-v1", 1024)
    assert reasoning == 1500, (
        "1024 plus the 333-token headroom is 1357, and the floor under a reasoning model's "
        "completion is 1500, so the ask is the floor")
    assert budget.prompt_allowance(8000, reasoning) == 6500
    assert budget.prompt_allowance(8000, plain) == 6976, (
        "a model that does not reason is asked for exactly the answer and is never floored")


def test_a_413_ceiling_caps_the_next_prompt_and_leaves_room_for_the_completion(conn, project) -> None:
    """The ceiling is a consumer, not a label: the next attempt is packed to what it leaves."""
    stage, attempt = _stage_and_attempt(conn, project)
    _record_ceiling(conn, attempt, 8000, "stub-author-v1")
    pin = {"model_id": "stub-author-v1"}
    assert runner._shrink_to_the_ceiling(conn, stage, pin, None, wanted=1024, headroom=0).budget == 6976, (
        "8000 less the 1024-token answer; this model does not reason, so it needs no headroom")
    assert runner._shrink_to_the_ceiling(conn, stage, pin, 2000, wanted=1024, headroom=0).budget == 2000, (
        "a prompt budget already below the allowance is not raised by the ceiling")


def test_the_answer_budget_is_the_requests_ask_and_not_the_prompt_budget(conn, project) -> None:
    """The defect the mentor found: with a real pin the prompt budget is window-derived and huge, so
    reading it as the answer budget computes a completion larger than the whole ceiling, leaves zero
    for the prompt, and packs an empty request."""
    stage, attempt = _stage_and_attempt(conn, project)
    _record_ceiling(conn, attempt, 8000, "stub-author-v1")
    pin = {"model_id": "stub-author-v1", "context_tokens": 32000}
    context_budget = 32000 - 32000 // 4
    assert context_budget == 24000, "the prompt budget for this pin"
    assert runner._shrink_to_the_ceiling(conn, stage, pin, context_budget, wanted=1024, headroom=0).budget == 6976, (
        "the answer budget is the 1024 the request asks for, not the 24000 the prompt may use; "
        "reading the prompt budget as the answer gives zero here")


def test_a_ceiling_that_cannot_cover_the_completion_refuses_instead_of_packing_nothing(
        conn, project) -> None:
    stage, attempt = _stage_and_attempt(conn, project)
    _record_ceiling(conn, attempt, 8000, "stub-author-v1")
    pin = {"model_id": "stub-author-v1", "context_tokens": 32000}
    with pytest.raises(runner.RunRefused) as caught:
        runner._shrink_to_the_ceiling(conn, stage, pin, 24000, wanted=24000, headroom=0)
    assert "8000" in str(caught.value) and "24000" in str(caught.value), (
        "the refusal names the ceiling and the answer it cannot cover")


def test_a_413_measured_on_another_model_does_not_shrink_this_prompt(conn, project) -> None:
    """A ceiling is a fact about one model. The fixture registry has one model per provider, so the
    second row is added here rather than the test being skipped."""
    db.x(conn, """
        INSERT INTO model_registry (id, tier, provider_id, model_id, family, context_tokens,
                                    supports_json_schema, enabled, capabilities,
                                    terms_reference, terms_source, terms_checked_on)
        VALUES ('stub-author-v1-alt', 'cheap', 'local-stub', 'stub-author-v1-alt', 'stub', 32000,
                true, true, ARRAY['json_schema'],
                'no terms to read: this test row sits on a local slot',
                'local://test/no-terms', '2026-12-05')
        ON CONFLICT (id) DO NOTHING
        """)
    stage, attempt = _stage_and_attempt(conn, project)
    _record_ceiling(conn, attempt, 8000, "stub-author-v1-alt")
    pin = {"model_id": "stub-author-v1", "context_tokens": 32000}
    assert runner._shrink_to_the_ceiling(conn, stage, pin, 24000, wanted=1024, headroom=0) is None, (
        "a ceiling measured on another model says nothing about this one")
    db.x(conn, "UPDATE attempt SET model_id = 'stub-author-v1' WHERE id = %s", (attempt["id"],))
    assert runner._shrink_to_the_ceiling(conn, stage, pin, 24000, wanted=1024, headroom=0).budget == 6976, (
        "the same ceiling does apply once it was measured on the model this stage pins")


def test_a_413_recorded_on_another_stage_kind_does_not_shrink_this_prompt(conn, project) -> None:
    stage, attempt = _stage_and_attempt(conn, project)
    _record_ceiling(conn, attempt, 8000, "stub-author-v1")
    db.x(conn, "UPDATE attempt SET error_class = 'rate_limited' WHERE id = %s", (attempt["id"],))
    pin = {"model_id": "stub-author-v1", "context_tokens": 32000}
    assert runner._shrink_to_the_ceiling(conn, stage, pin, 24000, wanted=1024, headroom=0) is None, (
        "only a request-too-large answer carries a ceiling to shrink to")


def _measured_ceiling(conn, stage: dict, *, ceiling: int, model_id: str = "stub-author-v1",
                      provider_id: str = "local-stub") -> None:
    """The 413 that taught this stage its provider's per-request ceiling, as the runner records it."""
    attempt_id = "00000000-0000-0000-0000-00000000a0ff"
    db.x(conn, """
        INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id,
                             model_id, prompt_hash, input_bundle_hash, idempotency_key, status,
                             error_class, shrink_to, finished_at)
        VALUES (%s, %s, 1, 0, 'author', 'T1', %s, %s, 'p', 'i0', %s, 'provider_error',
                'request_too_large', %s, now())
        """, (attempt_id, stage["id"], provider_id, model_id, attempt_id, ceiling))


def _cut_attempt(conn, project, *, prompt_tokens: int, asked: int, headroom: int,
                 ceiling: int | None = 8000) -> tuple[dict, dict]:
    """A stage and an attempt that was cut, with what the call estimated before it was made.

    The attempt is pinned to the model the captures came from, because whether a missing reasoning
    count is a censored sample or simply not a thing this model does is decided by what the model is
    declared to be, and a stub model would decide it the other way.
    """
    stage, attempt = _window_attempt(conn, project)
    if ceiling is not None:
        _measured_ceiling(conn, stage, ceiling=ceiling, model_id="openai/gpt-oss-120b",
                          provider_id="groq")
    db.x(conn, "UPDATE attempt SET tokens_estimated_in = %s, tokens_estimated_out = %s, "
               "reasoning_headroom = %s WHERE id = %s",
         (prompt_tokens, asked, headroom, attempt["id"]))
    return stage, db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt["id"],))


def test_a_cut_completion_is_a_measurement_and_earns_one_computed_retry(conn, project) -> None:
    """R9-12: the usage on the failing call says how much room it needed, so the retry is computed."""
    from pipe.adapters.base import Usage

    stage, attempt = _cut_attempt(conn, project, prompt_tokens=1000, asked=1357, headroom=333)
    usage = Usage(status=Usage.VALID, input_tokens=1000, output_tokens=600, reasoning_tokens=500)
    answer = failures.classify(TruncatedCompletion("length", usage=usage), now=MOMENT)
    assert answer.kind == failures.OUTPUT_TRUNCATED
    assert answer.usage is usage, "the measurement travels with the classification"

    outcome = failures.apply(conn, stage=stage, attempt=attempt, answer=answer, now=MOMENT)
    corrected = 1024 + 500 + budget.TRUNCATION_MARGIN_TOKENS
    assert outcome["attempt"]["reasoning_tokens"] == 500, (
        "the cut call is stored as an observation even though its body never parsed")
    assert outcome["attempt"]["corrected_completion"] == corrected
    assert outcome["attempt"]["retry_policy"] == "scheduled"
    assert outcome["attempt"]["retry_count"] == 1, "one correction retry, counted"
    assert outcome["stage"]["next_attempt_at"] == MOMENT
    assert "what the cut call spent 500" in outcome["stage"]["waiting_reason"]
    assert str(corrected) in outcome["stage"]["waiting_reason"], (
        "the reason carries the arithmetic a reader can check")
    assert budget.TRUNCATION_MARGIN_TOKENS == 128, "the margin is a source literal with its own test"


def test_a_corrected_ask_that_cannot_fit_the_ceiling_holds_with_the_arithmetic(conn, project) -> None:
    from pipe.adapters.base import Usage

    stage, attempt = _cut_attempt(conn, project, prompt_tokens=7000, asked=1357, headroom=333)
    usage = Usage(status=Usage.VALID, input_tokens=7000, output_tokens=600, reasoning_tokens=500)
    outcome = failures.apply(conn, stage=stage,
                             attempt=attempt,
                             answer=failures.classify(TruncatedCompletion("length", usage=usage),
                                                      now=MOMENT), now=MOMENT)
    assert outcome["attempt"]["corrected_completion"] is None, "no correction is recorded for a hold"
    assert outcome["attempt"]["retry_policy"] == "held"
    assert outcome["attempt"]["reasoning_tokens"] == 500, "the measurement is kept even when held"
    assert "8000-token per-request ceiling a 413 measured" in outcome["stage"]["waiting_reason"], (
        "the admission test names the budget it used and where the number came from")
    assert "1652 completion tokens" in outcome["stage"]["waiting_reason"]


def test_the_plans_worked_example_recomputes_from_the_constants() -> None:
    """The plan states the formula and one example; the example is held to the code, not to prose.

    The failure this prevents is the one this leg had twice: a number in the plan that the constants
    stopped producing, with nothing to notice it.
    """
    plan = (paths.ROOT / "docs" / "m2-execution-plan.md").read_text()
    window = 8000
    reasoning_ask = budget.output_budget("openai/gpt-oss-120b", 1024)
    plain_ask = budget.output_budget("stub-author-v1", 1024)
    reasoning_room = budget.prompt_allowance(window, reasoning_ask)
    plain_room = budget.prompt_allowance(window, plain_ask)
    assert (reasoning_ask, reasoning_room) == (1500, 6500)
    assert plain_room == 6976
    assert "8000 - 1500 = 6500" in plan, "the example the plan carries is the one the code produces"
    assert str(budget.COMPLETION_FLOOR_TOKENS) in plan
    assert str(budget.TRUNCATION_MARGIN_TOKENS) in plan


def test_the_completion_floor_is_a_source_literal_and_a_model_that_reasons_is_never_under_it(
        ) -> None:
    """The floor is the provider's documented range, not a caller's dial.

    1500 is the bottom of the practical completion floor Groq documents for gpt-oss. A caller that
    asks for a short answer still gets a completion the model can think inside, and a model that does
    not reason is asked for exactly what the caller wanted, because nothing of its budget is spent
    thinking.
    """
    assert budget.COMPLETION_FLOOR_TOKENS == 1500, (
        "the bottom of the documented 1500-2000 range, and a source literal a test holds")
    for answer in (1, 512, 1024, 1167):
        assert budget.output_budget("openai/gpt-oss-120b", answer) == 1500, (
            f"a {answer}-token answer is asked for as the floor")
    assert budget.output_budget("openai/gpt-oss-120b", 1357) == 1690, (
        "above the floor the ask is the answer plus the headroom")
    assert budget.output_budget("openai/gpt-oss-120b", 2048) == 2381, (
        "above the floor the ask is the answer plus the headroom, not the floor")
    assert budget.output_budget("stub-author-v1", 1) == 1, "a model that does not reason is never floored"


def test_a_cut_on_a_model_that_does_not_reason_is_corrected_and_not_held(conn, project) -> None:
    """The branch the floor needs: a cut with no reasoning count is only censored if the model thinks.

    The decision is the model's declared capability, never the absence of the number. Here the model
    is declared not to reason, so nothing of the completion went to thinking, the cut is the answer
    itself, and the retry is the answer plus the margin. The basis says so in words that cannot be
    read as a sample of zero reasoning.
    """
    from pipe.adapters.base import Usage

    stage, attempt = _stage_and_attempt(conn, project)
    _measured_ceiling(conn, stage, ceiling=8000)
    db.x(conn, "UPDATE attempt SET tokens_estimated_in = 900, tokens_estimated_out = 300, "
               "reasoning_headroom = 0 WHERE id = %s", (attempt["id"],))
    attempt = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt["id"],))
    usage = Usage(status=Usage.VALID, input_tokens=900, output_tokens=300, reasoning_tokens=None)
    outcome = failures.apply(conn, stage=stage, attempt=attempt,
                             answer=failures.classify(TruncatedCompletion("length", usage=usage),
                                                      now=MOMENT), now=MOMENT)
    assert outcome["attempt"]["retry_policy"] == "scheduled", (
        "a model that does not reason is never held for a reasoning count it never reports")
    assert outcome["attempt"]["corrected_completion"] == 300 + budget.TRUNCATION_MARGIN_TOKENS
    reason = outcome["stage"]["waiting_reason"]
    assert "does not reason" in reason
    assert "not a sample of zero reasoning" in reason, (
        "the basis cannot be confused with a model that reasoned nothing")


def test_a_cut_on_a_model_that_reasons_with_no_count_still_holds(conn, project) -> None:
    """The other side of the same branch: the number is missing, and the model does think."""
    from pipe.adapters.base import Usage

    stage, attempt = _window_attempt(conn, project)
    db.x(conn, "UPDATE attempt SET tokens_estimated_in = 900, tokens_estimated_out = 1500, "
               "reasoning_headroom = 333 WHERE id = %s", (attempt["id"],))
    attempt = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt["id"],))
    usage = Usage(status=Usage.VALID, input_tokens=900, output_tokens=1500, reasoning_tokens=None)
    outcome = failures.apply(conn, stage=stage, attempt=attempt,
                             answer=failures.classify(TruncatedCompletion("length", usage=usage),
                                                      now=MOMENT), now=MOMENT)
    assert outcome["attempt"]["retry_policy"] == "held"
    assert "reasons" in outcome["stage"]["waiting_reason"]
    assert "censored" in outcome["stage"]["waiting_reason"]


def test_a_second_truncation_at_the_corrected_ask_is_held(conn, project) -> None:
    from pipe.adapters.base import Usage

    stage, attempt = _cut_attempt(conn, project, prompt_tokens=1000, asked=1652, headroom=628)
    db.x(conn, "UPDATE attempt SET retry_count = 1 WHERE id = %s", (attempt["id"],))
    attempt = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt["id"],))
    usage = Usage(status=Usage.VALID, input_tokens=1000, output_tokens=600, reasoning_tokens=520)
    outcome = failures.apply(conn, stage=stage,
                             attempt=attempt,
                             answer=failures.classify(TruncatedCompletion("length", usage=usage),
                                                      now=MOMENT), now=MOMENT)
    assert outcome["attempt"]["retry_policy"] == "held"
    assert "already spent" in outcome["stage"]["waiting_reason"]


def test_the_next_attempt_asks_for_the_recorded_correction(conn, project) -> None:
    """The retry's room comes from the row the cut left, and the retry names that row."""
    from pipe.adapters.base import Usage

    stage, attempt = _cut_attempt(conn, project, prompt_tokens=1000, asked=1357, headroom=333)
    usage = Usage(status=Usage.VALID, input_tokens=1000, output_tokens=600, reasoning_tokens=500)
    failures.apply(conn, stage=stage, attempt=attempt,
                   answer=failures.classify(TruncatedCompletion("length", usage=usage), now=MOMENT),
                   now=MOMENT)
    correction = runner._recorded_correction(conn, stage, 1024)
    assert correction is not None
    headroom, basis, from_attempt, index = correction
    assert headroom == 500 + budget.TRUNCATION_MARGIN_TOKENS
    assert from_attempt == attempt["id"], "the retry can name the attempt it answers"
    assert index == 1, "and which retry of it this is, read from the cut row rather than counted"
    assert "cut at the budget" in basis


def test_a_retry_always_asks_for_more_room_than_the_call_that_was_cut(conn, project) -> None:
    """A call cut because the answer ran out, not the thinking, must still get more room.

    asked 1357 = wanted 1024 + headroom 333, and this call reasoned only 100. Answer plus observed
    reasoning is 1124, which is smaller than the ask that was already cut: a retry built from it
    would be cut in the same place and spend the one retry.
    """
    from pipe.adapters.base import Usage

    stage, attempt = _cut_attempt(conn, project, prompt_tokens=1000, asked=1357, headroom=333)
    usage = Usage(status=Usage.VALID, input_tokens=1000, output_tokens=900, reasoning_tokens=100)
    outcome = failures.apply(conn, stage=stage, attempt=attempt,
                             answer=failures.classify(TruncatedCompletion("length", usage=usage),
                                                      now=MOMENT), now=MOMENT)
    corrected = outcome["attempt"]["corrected_completion"]
    assert corrected is not None, "this cut fits, so it earns its retry"
    assert corrected == budget.COMPLETION_FLOOR_TOKENS + budget.TRUNCATION_MARGIN_TOKENS, (
        "answer 1024 plus this stage's 333 of headroom is 1357, which is under the 1500 floor, so "
        "the retry asks for the floor plus the margin")
    assert corrected > 1357, "the retry carries strictly more room than the call it replaces"
    assert "asked for 1357" in outcome["stage"]["waiting_reason"], (
        "the arithmetic names the ask that was already cut")


def test_no_measured_ceiling_holds_rather_than_trusting_the_context_window(conn, project) -> None:
    """The model's context window is not the per-request ceiling, so it is not the admission test."""
    from pipe.adapters.base import Usage

    stage, attempt = _cut_attempt(conn, project, prompt_tokens=1000, asked=1357, headroom=333,
                                  ceiling=None)
    db.x(conn, "UPDATE model_registry SET context_tokens = 131072 WHERE model_id = 'stub-author-v1'")
    usage = Usage(status=Usage.VALID, input_tokens=1000, output_tokens=900, reasoning_tokens=100)
    outcome = failures.apply(conn, stage=stage, attempt=attempt,
                             answer=failures.classify(TruncatedCompletion("length", usage=usage),
                                                      now=MOMENT), now=MOMENT)
    assert outcome["attempt"]["corrected_completion"] is None
    assert outcome["attempt"]["retry_policy"] == "held"
    assert "no per-request ceiling has been measured" in outcome["stage"]["waiting_reason"]
    assert "context window is not that number" in outcome["stage"]["waiting_reason"]


# --- the retry, end to end through the author path --------------------------

GROQ_ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"
ACTIVATION_QUOTE = "I authorise the pipeline to use this provider for synthetic work"


def _activated_repo(tmp_path, provider: str):
    """One commit holding one allowlist entry and the record it quotes, as activation reads it."""
    import hashlib as _hashlib
    import subprocess

    root = tmp_path / "retry-repo"
    (root / "fixtures").mkdir(parents=True)
    (root / "docs").mkdir()
    record = root / "docs" / f"decision-{provider}.md"
    record.write_text(f"# owner decision\n\n{ACTIVATION_QUOTE}\n", encoding="utf-8")
    (root / "fixtures" / "provider_activation.json").write_text(json.dumps({"entries": [{
        "provider": provider,
        "activated_on": "2026-12-08",
        "record_path": f"docs/decision-{provider}.md",
        "record_sha256": _hashlib.sha256(record.read_text(encoding="utf-8").encode()).hexdigest(),
        "decision_quote": ACTIVATION_QUOTE,
    }]}, indent=2), encoding="utf-8")
    for args in (("init", "-q"), ("config", "user.email", "retry@example.invalid"),
                 ("config", "user.name", "retry test"), ("add", "-A"),
                 ("commit", "-q", "-m", "activate")):
        done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
        assert done.returncode == 0, done.stderr
    return root


def _resolver(root):
    from pipe import activation

    def resolve(provider_id: str):
        try:
            return activation.require_activated(root, provider_id)
        except activation.ActivationRefused:
            return None
    return resolve


def _groq_rows(conn) -> None:
    db.x(conn, "INSERT INTO provider (id, name, allowed_data_classes, terms_url, status) "
               "VALUES ('groq', 'groq', '{synthetic,public}', 'https://example.invalid', 'active') "
               "ON CONFLICT (id) DO UPDATE SET status = 'active'")
    # the registry id is the pin's handle; model_id is the name the family rules read, so it has to
    # be the real one or the pipeline cannot tell that this model reasons out of its own budget
    db.x(conn, "INSERT INTO model_registry (id, tier, provider_id, model_id, family, context_tokens, "
               "supports_json_schema, capabilities, enabled, checked_on, terms_reference, "
               "terms_source, terms_checked_on) VALUES "
               "('openai/gpt-oss-120b', 'T1', 'groq', 'openai/gpt-oss-120b', 'openai-shape', 8000, "
               "true, '{json_schema}', true, '2026-12-08', 'the clause as this test read it', "
               " 'https://example.invalid/model-terms', CURRENT_DATE) "
               "ON CONFLICT DO NOTHING")
    # the registry row for (groq, openai/gpt-oss-120b) may already be seeded, under a different
    # registry id, so the pin points at whichever row actually holds that wire model
    row = db.q1(conn, "SELECT id FROM model_registry WHERE provider_id = 'groq' "
                      "AND model_id = 'openai/gpt-oss-120b'")
    db.x(conn, "UPDATE stage_model_pin SET primary_model_id = %s, "
               "pinned_on = '2026-12-08', "
               "record_path = 'docs/00-m0-decisions/13-model-pin-2026-12-09.md', "
               " basis = 'this test moves the pin to openai/gpt-oss-120b on the same provider, as a model change' "
               "WHERE stage_key = 'requirements' AND role = 'author'", (row["id"],))


def _answer(finish_reason: str, *, reasoning: int | None, text: str) -> str:
    body = {"id": "chatcmpl-retry", "model": "openai/gpt-oss-120b",
            "choices": [{"message": {"content": text}, "finish_reason": finish_reason}],
            "usage": {"prompt_tokens": 900, "completion_tokens": 40, "total_tokens": 940}}
    if reasoning is not None:
        body["usage"]["completion_tokens_details"] = {"reasoning_tokens": reasoning}
    return json.dumps(body)


def test_the_captured_one_token_cut_holds_because_it_reports_no_reasoning(conn, project) -> None:
    """The real body of a call cut at 1 token: no completion_tokens_details, so nothing to compute."""
    from test_adapters import REQUEST as WIRE_REQUEST

    from pipe.adapters import build
    from pipe.adapters.base import WireAnswer

    captures = json.loads((paths.ROOT / "fixtures" / "adapters" / "groq-truncation-captures.json")
                          .read_text(encoding="utf-8"))["captures"]
    cut = captures["truncation_1"]
    prepared = build("groq").prepare(WIRE_REQUEST)
    with pytest.raises(TruncatedCompletion) as caught:
        build("groq").parse(prepared, WireAnswer(status=cut["status"], raw=cut["body"], headers={}))
    usage = caught.value.usage
    assert usage is not None and usage.reasoning_tokens is None, (
        "the captured body has no reasoning count, which is the hold path")

    stage, attempt = _cut_attempt(conn, project, prompt_tokens=237, asked=1357, headroom=333)
    outcome = failures.apply(conn, stage=stage, attempt=attempt,
                             answer=failures.classify(caught.value, now=MOMENT), now=MOMENT)
    assert outcome["attempt"]["retry_policy"] == "held"
    assert "reported no reasoning count" in outcome["stage"]["waiting_reason"]


def _cut_then_retry(conn, store, project, tmp_path, monkeypatch) -> dict:
    """Drive one cut completion through runner._author, then the retry it earned."""
    import wire_harness

    from pipe import state

    root = _activated_repo(tmp_path, "groq")
    _groq_rows(conn)
    # This test is about the retry mechanics on Groq's 8,000-token ceiling, so the stage declares an
    # answer that fits that ceiling. The shipped catalog declares 14,000 for the free endpoint the
    # tree runs on now, which would not fit here and would change what the retry can ask for.
    db.x(conn, "UPDATE stage_def SET answer_tokens = 1024 WHERE key = 'requirements'")
    stage = projects.stage_row(conn, project["id"], "requirements")
    _measured_ceiling(conn, stage, ceiling=8000, model_id="openai/gpt-oss-120b",
                      provider_id="groq")
    monkeypatch.setattr("pipe.routed_call.authorization_for", _resolver(root))
    wire, _built = wire_harness.install(monkeypatch)

    captures = json.loads((paths.ROOT / "fixtures" / "adapters" / "groq-truncation-captures.json")
                          .read_text(encoding="utf-8"))["captures"]
    cut = captures["truncation_24"]
    wire.responses[GROQ_ENDPOINT] = (cut["status"], cut["body"])
    with pytest.raises(runner.RunRefused):
        runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)

    first = db.q1(conn, "SELECT * FROM attempt WHERE stage_id = %s AND error_class = "
                        "'output_truncated' ORDER BY started_at LIMIT 1", (stage["id"],))
    parked = projects.stage_row(conn, project["id"], "requirements")
    state.transition(conn, parked, "ready", actor="orchestrator", reason="the retry is due")
    whole = json.dumps(runner.StubAgents().author_output("requirements"))
    wire.responses[GROQ_ENDPOINT] = (200, _answer("stop", reasoning=None, text=whole))
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    authored = db.q(conn, "SELECT * FROM attempt WHERE stage_id = %s AND kind = 'author' "
                          "AND error_class IS DISTINCT FROM 'request_too_large' "
                          "ORDER BY started_at", (stage["id"],))
    return {"first": first, "parked": parked, "authored": authored, "wire": wire,
            "cut": cut, "stage": stage}


def test_a_cut_completion_earns_a_second_attempt_row_that_names_the_first(
        conn, store, project, tmp_path, monkeypatch) -> None:
    """The composition the AST check could not see: runner._author, a real adapter, a real body.

    The first answer is the captured 24-token probe: 200, finish_reason length, empty content,
    reasoning 22 of 24.
    """
    run = _cut_then_retry(conn, store, project, tmp_path, monkeypatch)
    first, authored = run["first"], run["authored"]
    assert json.loads(run["cut"]["body"])["choices"][0]["message"]["content"] == "", (
        "the captured cut answer carries no content, only thinking")
    assert first["reasoning_tokens"] == 22, (
        "the cut call is stored as a measurement, taken from the captured usage block")
    assert first["corrected_completion"] is not None, "the cut earned a retry that fits the window"
    assert first["corrected_completion"] > first["tokens_estimated_out"], (
        "the retry asks for more than the call that was cut")
    assert run["parked"]["state"] == "waiting_provider", "the retry is a parked stage"
    assert run["parked"]["retry_policy"] == "scheduled"
    assert len(authored) == 2, "the retry is its own attempt row, not a rewrite of the first"
    assert authored[1]["retry_of"] == first["id"], "the retry names the attempt it answers"
    assert authored[1]["status"] == "ok", "and the second call is the one that produced the answer"


def test_the_retry_request_carries_the_corrected_budget(
        conn, store, project, tmp_path, monkeypatch) -> None:
    run = _cut_then_retry(conn, store, project, tmp_path, monkeypatch)
    corrected = run["first"]["corrected_completion"]
    # call 0 is the cut author call; call 1 is the retry. The gate critic calls come after it, so
    # the last call on the wire is not the one this is about.
    sent = json.loads(run["wire"].calls[1].body)
    second = run["authored"][1]
    assert sent["max_completion_tokens"] >= corrected, (
        f"the retry asks for {sent['max_completion_tokens']}, the correction recorded {corrected}; "
        f"first asked {run['first']['tokens_estimated_out']} headroom {run['first']['reasoning_headroom']} "
        f"corrected {corrected}; second row headroom {second['reasoning_headroom']} "
        f"asked {second['tokens_estimated_out']} retry_of {second['retry_of']}")


def test_a_cut_call_is_a_floor_and_never_a_headroom_sample(conn, project) -> None:
    """A censored count must not become the stage's own headroom: it is the number that was too small."""
    _groq_rows(conn)
    stage, attempt = _stage_and_attempt(conn, project)
    whole_id = "00000000-0000-0000-0000-00000000a003"
    db.x(conn, """
        INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id,
                             model_id, prompt_hash, input_bundle_hash, idempotency_key, status,
                             reasoning_tokens)
        VALUES (%s, %s, 1, 1, 'author', 'T1', 'groq', 'openai/gpt-oss-120b', 'p', 'i3', %s, 'ok',
                500)
        """, (whole_id, stage["id"], whole_id))
    # the cut call was stopped at a 900-token budget, so its count is a floor at 900 and would be
    # the largest number in the sample if it were allowed in
    db.x(conn, "UPDATE attempt SET reasoning_tokens = 900, error_class = 'output_truncated', "
               "model_id = 'openai/gpt-oss-120b', provider_id = 'groq' WHERE id = %s",
         (attempt["id"],))

    headroom, basis = runner._reasoning_headroom(conn, stage_id=stage["id"],
                                                 model_id="openai/gpt-oss-120b", reasoning_effort=None)
    assert headroom == 500, "the completed call is the sample; the cut call is not"
    assert "1 call" in basis, f"the basis says how many samples it used: {basis}"


def test_the_retry_key_is_read_from_the_cut_row_so_a_rerun_finds_the_same_row(conn, project) -> None:
    """The crash window: a run stopped between scheduling the retry and making it.

    The retry index is written on the cut attempt when the retry is scheduled, and the retry's key
    is built from that stored number. Re-entering therefore computes the same key and finds the row
    it already made: one retry, not two and not none.
    """
    from pipe import attempts

    stage, attempt = _stage_and_attempt(conn, project)
    db.x(conn, "UPDATE attempt SET retry_index = 1 WHERE id = %s", (attempt["id"],))
    from pipe import registry

    pin = registry.model_pin(conn, "requirements", "author")
    assert pin is not None

    def open_retry(index: int):
        return attempts.get_or_create(
            conn, stage=stage, kind="author", inner_index=0, pin=pin, prompt_hash="p",
            input_bundle_hash="b", input_version_ids=[], retry_of=attempt["id"],
            retry_index=index)

    first, created_first = open_retry(1)
    again, created_again = open_retry(1)
    assert created_first is True and created_again is False, (
        "the re-run finds the retry it already made instead of making a second")
    assert again["id"] == first["id"]
    second, created_second = open_retry(2)
    assert created_second is True and second["id"] != first["id"], (
        "a different retry index is a different row, so the index is what distinguishes them")
    rows = db.q(conn, "SELECT id FROM attempt WHERE retry_of = %s AND retry_index = 1",
                (attempt["id"],))
    assert len(rows) == 1, "one retry for this index, however many times the run is re-entered"


def test_the_correction_index_reads_the_row_it_answers_and_defaults_to_one(conn, project) -> None:
    """The retry key comes from the attempt that was cut, never from a counter.

    Two cases: no retry recorded yet, where the index is 1 and the row's NULL must not leak into
    the key, and a second retry, where the index is the row's own 2 rather than a constant. The
    survivor this covers is runner.py L273, ``row["retry_index"] or 1``, which survives a suite
    that only ever exercises the first retry, where 1 and 1 are the same answer.
    """
    from pipe import runner

    stage, attempt = _stage_and_attempt(conn, project)
    db.x(conn,
         "UPDATE attempt SET corrected_completion = 900, retry_index = NULL, finished_at = now() "
         "WHERE id = %s", (attempt["id"],))
    headroom, basis, attempt_id, index = runner._recorded_correction(conn, stage, 600)
    assert (headroom, index, attempt_id) == (300, 1, attempt["id"])
    assert "900 completion tokens" in basis

    db.x(conn, "UPDATE attempt SET retry_index = 2 WHERE id = %s", (attempt["id"],))
    headroom, basis, attempt_id, index = runner._recorded_correction(conn, stage, 600)
    assert index == 2, (
        "the index is the row's own, so a second retry cannot reuse the first retry's key")
