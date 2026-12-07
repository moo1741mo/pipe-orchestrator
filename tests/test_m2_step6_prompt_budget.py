"""The author prompt budget: the model's window less a quarter of it, never below one token.

The budget decides whether a pack is built whole or reduced, so the number itself is the thing
worth pinning: a different reserve silently changes which projects get a reduced prompt.
"""
from __future__ import annotations

from pipe import runner


def test_the_prompt_budget_is_the_window_less_a_quarter_of_it():
    assert runner._context_budget({"context_tokens": 8000}) == 6000
    assert runner._context_budget({"context_tokens": 4000}) == 3000


def test_the_prompt_budget_never_falls_below_one_token():
    # a window so small the reserve would leave nothing still asks for one token, not two
    assert runner._context_budget({"context_tokens": 1}) == 1


def test_no_window_in_the_registry_means_no_budget():
    # no window is not a budget of zero: the prompt is built whole rather than guessed at
    assert runner._context_budget({}) is None
    assert runner._context_budget({"context_tokens": None}) is None
    assert runner._context_budget({"context_tokens": 0}) is None
