"""The critic attempt is recorded without the provider ever being called.

An open defect, pinned rather than papered over. ``review._record_review`` creates the critic
attempt and finishes it with ``serving_transport="stub"`` and no usage, whatever the verdict says:
the verdict is the one the caller passes, so the row the bundle calls the critic's attempt is
bookkeeping for a call that never happened. On a live run that reads as a green critic while
nothing critiqued the bundle, which is the worst shape a green can take.

The test reads the function's own source, because the property is structural: the review path
never reaches the execution path, so no critic call can have happened. It is strict xfail: it
asserts the defect is still there, and when the critic really calls its pinned model the test
turns into an XPASS, which is the signal to delete it and assert the real call instead.
"""

from __future__ import annotations

import inspect

import pytest

from pipe import review


@pytest.mark.xfail(strict=True, reason="open defect: the critic attempt is finished as a stub "
                                      "without any provider call")
def test_the_critic_attempt_is_finished_without_a_provider_call() -> None:
    source = inspect.getsource(review._record_review)
    assert 'serving_transport="stub"' not in source, (
        "the critic attempt is finished as a stub: the bundle shows a critic attempt that never "
        "called the pinned critic model")
    assert "execution.run" in source or "routed_call" in source, (
        "the review path never reaches the execution path, so no critic call can have happened")
