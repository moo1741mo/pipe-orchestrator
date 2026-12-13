"""The gate battery must not run on a cluster it did not prove alive.

A data directory left behind by an earlier run can outlive its postmaster. pgserver hands back
a URI for it anyway, and every database test then fails at setup, which reads as hundreds of
broken tests instead of one broken provision. The provisioner therefore proves the cluster
answers before any gate uses it, keeps a dead directory instead of deleting it, and starts the
replacement at a fresh path (pgserver memoises a server per data directory, so asking it again
for the vacated path hands back the dead one).
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load_gates(name: str = "m1_gates"):
    """The script named ``name`` under scripts/. The name is spelled at each call so the check that
    every patch still reaches its target can resolve the module the patch is on."""
    spec = importlib.util.spec_from_file_location(f"{name}_under_test", ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _FakeServer:
    def __init__(self, uri: str) -> None:
        self._uri = uri

    def get_uri(self) -> str:
        return self._uri


def _fake_pgserver(monkeypatch, uri_for_path) -> list[str]:
    asked: list[str] = []

    def get_server(path: str):
        asked.append(path)
        return _FakeServer(uri_for_path(path))

    module = ModuleType("pgserver")
    module.get_server = get_server  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "pgserver", module)
    return asked


def test_a_dead_cluster_directory_is_kept_aside_and_replaced(tmp_path, monkeypatch):
    gates = _load_gates("m1_gates")
    dead = tmp_path / "pg"
    dead.mkdir()
    (dead / "PG_VERSION").write_text("15\n")

    asked = _fake_pgserver(monkeypatch, lambda path: f"postgresql:///postgres?host={path}")
    monkeypatch.setattr(gates, "_cluster_answers", lambda uri: "pg.stale-" not in uri and "pg-" in uri)

    uri = gates.provision_cluster(tmp_path)

    assert (tmp_path / "pg").exists() is False, "the dead directory was left where it was"
    kept = sorted(p.name for p in tmp_path.iterdir())
    assert any(name.startswith("pg.stale-") for name in kept), f"nothing kept: {kept}"
    assert asked[0].endswith("/pg")
    assert asked[-1] != asked[0], "the replacement reused the vacated path, which pgserver memoises"
    assert Path(asked[-1]).name.startswith("pg-"), asked[-1]
    assert uri.endswith(asked[-1]), f"the DSN does not name the cluster that was started: {uri}"


def test_a_live_cluster_is_reused_and_nothing_is_moved(tmp_path, monkeypatch):
    gates = _load_gates("m1_gates")
    live = tmp_path / "pg"
    live.mkdir()

    _fake_pgserver(monkeypatch, lambda path: f"postgresql:///postgres?host={path}")
    monkeypatch.setattr(gates, "_cluster_answers", lambda uri: True)

    uri = gates.provision_cluster(tmp_path)

    assert uri.endswith("/pg")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["pg"], "a live cluster was moved aside"


def test_a_replacement_that_does_not_answer_stops_the_run(tmp_path, monkeypatch):
    gates = _load_gates("m1_gates")
    (tmp_path / "pg").mkdir()
    _fake_pgserver(monkeypatch, lambda path: "postgresql:///postgres?host=" + path)
    monkeypatch.setattr(gates, "_cluster_answers", lambda uri: False)

    with pytest.raises(SystemExit) as stopped:
        gates.provision_cluster(tmp_path)
    assert "does not answer" in str(stopped.value)


def test_battery_checkout_distinguishes_untracked_output_from_covered_source(tmp_path):
    import subprocess

    subprocess.run(['git', 'init', '-q', str(tmp_path)], check=True)
    (tmp_path / 'var').mkdir()
    (tmp_path / 'var' / 'run.json').write_text('{}')
    (tmp_path / 'future.py').write_text('pass\n')
    status = _load_gates().start_checkout_status(tmp_path, {'files': [['future.py', 'digest']]})
    assert status == {'untracked_paths': ['future.py', 'var/run.json'], 'modified_tracked_paths': [],
                      'untracked_outside_digest_roots': ['var'], 'untracked_covered_paths': ['future.py']}
