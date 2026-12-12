"""Test-only substitution for the single execution path.

Nothing in ``src/`` imports this module, and no production function takes a parameter for what it
installs: it replaces the adapter the router builds and the transport the execution path constructs,
by patching the two names those functions resolve at call time. Every production signature stays
exactly as it ships, and the checks the real classes make are proved against the real classes in
``test_m2_step10_execution_path.py``.

The point of the shape is that the substitution cannot be mistaken for a production seam: there is
no parameter anywhere in ``src/`` that accepts a transport, a factory, an adapter or a reservation.
"""
from __future__ import annotations

from typing import Any

from pipe import adapters as adapters_mod
from pipe.adapters.transport import FixtureTransport


def install(monkeypatch: Any, *, answers: dict[str, tuple[int, str]] | None = None,
            adapter: Any = None) -> tuple[FixtureTransport, list[Any]]:
    """Patch the two names the execution path uses, and report the wire and what it built."""
    wire = FixtureTransport(dict(answers or {}))
    built: list[Any] = []

    def build(key: str, *, activation: Any = None) -> Any:
        made = adapter if adapter is not None else adapters_mod.IMPLEMENTED[key]()
        made.transport = wire
        built.append(made)
        return made

    def transport(*, activation: Any = None, reservation: Any = None, endpoint: Any = None,
                  credential_env: Any = None, data_class: str = "",
                  timeout_seconds: float = 30.0) -> FixtureTransport:
        return wire

    monkeypatch.setattr("pipe.adapters.build", build)
    monkeypatch.setattr("pipe.execution.LiveTransport", transport)
    return wire, built
