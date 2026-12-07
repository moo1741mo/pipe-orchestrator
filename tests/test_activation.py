"""Step 1: the activation allowlist, and the gate that binds it to the owner's record.

Every test here builds its own git repository, so "committed tree" means exactly that: the
record is read with git show at the activation commit, never from the working directory.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path

import pytest

from pipe import activation

RECORD = "docs/00-m0-decisions/09-owner-decisions-2026-12-07.md"
QUOTE = "اختار دايما الافضل"


def _git(repo: Path, *args: str) -> str:
    result = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return result.stdout


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.email", "builder@example.test")
    _git(repo, "config", "user.name", "builder")
    return repo


def _write(repo: Path, path: str, text: str) -> None:
    target = repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def _commit(repo: Path, message: str) -> str:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", message)
    return _git(repo, "rev-parse", "HEAD").strip()


def _record_text(quote: str = QUOTE) -> str:
    return (
        "# Owner decisions\n\n"
        f"- He replied \"{quote}\" (Telegram message 72123069, 2026-12-07 at 10:48 EET), which\n"
        "  delegates the choice to the build side.\n"
    )


def _entry(record_text: str, **overrides) -> dict:
    entry = {
        "provider": "gemini",
        "activated_on": "2026-12-07",
        "record_path": RECORD,
        "record_sha256": hashlib.sha256(record_text.encode("utf-8")).hexdigest(),
        "decision_quote": QUOTE,
    }
    entry.update(overrides)
    return entry


def _allowlist(entries: list[dict]) -> str:
    return json.dumps({"schema_version": 1, "entries": entries}, indent=2) + "\n"


def _activated_repo(tmp_path: Path, **overrides) -> tuple[Path, dict, str]:
    repo = _repo(tmp_path)
    text = _record_text()
    entry = _entry(text, **overrides)
    _write(repo, RECORD, text)
    _write(repo, activation.ALLOWLIST_PATH, _allowlist([entry]))
    commit = _commit(repo, "activate gemini against the owner's record")
    return repo, entry, commit


def test_a_valid_entry_passes_and_names_the_commit_that_introduced_it(tmp_path: Path) -> None:
    repo, entry, commit = _activated_repo(tmp_path)
    live = activation.activated(repo)
    assert set(live) == {"gemini"}
    assert live["gemini"].commit == commit
    assert live["gemini"].record_path == RECORD


def test_an_entry_without_its_record_is_refused(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    entry = _entry(_record_text())
    _write(repo, activation.ALLOWLIST_PATH, _allowlist([entry]))
    _commit(repo, "an entry with no record")
    with pytest.raises(activation.ActivationRefused):
        activation.activated(repo)


def test_a_record_that_lives_only_in_the_working_directory_is_refused(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    text = _record_text()
    entry = _entry(text)
    _write(repo, activation.ALLOWLIST_PATH, _allowlist([entry]))
    _commit(repo, "activate against a record that was never committed")
    _write(repo, RECORD, text)  # present on disk, absent from every commit
    with pytest.raises(activation.ActivationRefused):
        activation.activated(repo)


def test_a_hash_that_does_not_match_the_committed_record_is_refused(tmp_path: Path) -> None:
    repo, entry, _ = _activated_repo(tmp_path, record_sha256="0" * 64)
    with pytest.raises(activation.ActivationRefused):
        activation.activated(repo)


def test_a_quote_that_is_not_in_the_record_is_refused(tmp_path: Path) -> None:
    repo, entry, _ = _activated_repo(tmp_path, decision_quote="a sentence he never wrote")
    with pytest.raises(activation.ActivationRefused):
        activation.activated(repo)


def test_editing_the_entry_after_activation_is_refused(tmp_path: Path) -> None:
    repo, entry, _ = _activated_repo(tmp_path)
    changed = dict(entry, decision_quote=QUOTE + " and something else")
    _write(repo, activation.ALLOWLIST_PATH, _allowlist([changed]))
    _commit(repo, "quietly widen the activation")
    with pytest.raises(activation.ActivationRefused):
        activation.activated(repo)


def test_editing_the_record_after_activation_is_reported_as_drift(tmp_path: Path) -> None:
    """The gate reads the activation commit, so the activation still holds; the edit is visible."""
    repo, entry, commit = _activated_repo(tmp_path)
    _write(repo, RECORD, _record_text() + "\nan extra paragraph nobody decided\n")
    _commit(repo, "edit the record afterwards")
    try:
        live = activation.activated(repo)
    except activation.ActivationRefused as refused:
        pytest.fail(
            "the gate refused after an edit that came later than the activation, so it re-read "
            f"the record at HEAD instead of the activation commit: {refused}")
    assert live["gemini"].commit == commit, "the gate must not re-read the record at HEAD"
    assert activation.record_drift(repo, entry) is True


def test_an_empty_allowlist_activates_nothing(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _write(repo, activation.ALLOWLIST_PATH, _allowlist([]))
    _commit(repo, "no provider activated")
    assert activation.activated(repo) == {}
    with pytest.raises(activation.ActivationRefused):
        activation.require_activated(repo, "gemini")


def test_a_configured_but_dormant_provider_is_refused(tmp_path: Path) -> None:
    repo, _, _ = _activated_repo(tmp_path)
    with pytest.raises(activation.ActivationRefused):
        activation.require_activated(repo, "groq")


def test_reactivation_is_bound_to_the_later_commit(tmp_path: Path) -> None:
    repo, entry, first = _activated_repo(tmp_path)
    _write(repo, activation.ALLOWLIST_PATH, _allowlist([]))
    _commit(repo, "remove the activation")
    text = _record_text() + "\nA second decision, on a later date.\n"
    second_entry = _entry(text)
    _write(repo, RECORD, text)
    _write(repo, activation.ALLOWLIST_PATH, _allowlist([second_entry]))
    second = _commit(repo, "activate again against the later record")
    live = activation.activated(repo)
    assert live["gemini"].commit == second
    assert live["gemini"].commit != first


def test_the_activation_gate_reads_no_database_and_no_status() -> None:
    """Activation is decided by the committed allowlist, not by provider.status.

    status records what the owner set and is what the database invariant checks; it is
    never the router's reason to pick a provider. The gate therefore holds no SQL at all.
    """
    source = Path(activation.__file__).read_text(encoding="utf-8")
    assert "psycopg" not in source
    assert "FROM provider" not in source


def test_no_routing_module_decides_on_provider_status() -> None:
    """Reading a provider row is fine; reading its status to decide a route is not.

    The pin path reads a provider's allowed data classes, which is a data-class decision, not a
    routing one. This test therefore looks for ``status`` inside a SELECT from the provider
    table, and allows only the modules that set or seed it.
    """
    src = Path(activation.__file__).resolve().parent
    readers = {}
    for path in src.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        # one SELECT list, up to the FROM that belongs to it: no swallowing of other queries
        for match in re.finditer(r"SELECT((?:(?!FROM)[\s\S])*?)FROM provider", text, re.I):
            if "status" in match.group(1).lower():
                readers.setdefault(path.name, []).append(" ".join(match.group(1).split()))
    assert set(readers) <= {"cli.py", "policy.py", "registry.py"}, readers
    pins_text = (src / "pins.py").read_text(encoding="utf-8")
    assert "allowed_data_classes" in pins_text
    assert "status" not in pins_text, "the pin path decides on data class, never on status"


def test_a_provider_activated_twice_binds_to_the_newest_introduction(tmp_path: Path) -> None:
    """Deletion and re-addition: the walk must not stop at the obsolete activation."""
    repo = _repo(tmp_path)
    first_text = _record_text()
    first = _entry(first_text)
    _write(repo, RECORD, first_text)
    _write(repo, activation.ALLOWLIST_PATH, _allowlist([first]))
    first_commit = _commit(repo, "activate against the first record")

    second_text = _record_text() + "\nA later decision, with the record rewritten.\n"
    second = _entry(second_text)
    _write(repo, RECORD, second_text)
    _write(repo, activation.ALLOWLIST_PATH, _allowlist([second]))
    second_commit = _commit(repo, "replace the activation with a new record")

    live = activation.activated(repo)
    assert live["gemini"].commit == second_commit
    assert live["gemini"].commit != first_commit
    assert live["gemini"].record_sha256 == second["record_sha256"]


def test_a_second_entry_for_another_provider_is_not_confused_with_the_first(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    text = _record_text()
    gemini = _entry(text)
    _write(repo, RECORD, text)
    _write(repo, activation.ALLOWLIST_PATH, _allowlist([gemini]))
    first_commit = _commit(repo, "activate gemini")
    groq = _entry(text, provider="groq")
    _write(repo, activation.ALLOWLIST_PATH, _allowlist([gemini, groq]))
    second_commit = _commit(repo, "add a second entry for a different provider")
    live = activation.activated(repo)
    assert live["gemini"].commit == first_commit
    assert live["groq"].commit == second_commit


def test_an_entry_that_arrived_on_a_merged_branch_is_bound_to_a_commit_holding_both(
        tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _write(repo, RECORD, _record_text())
    _commit(repo, "the record, on main")
    _git(repo, "checkout", "-b", "activation")
    entry = _entry(_record_text())
    _write(repo, activation.ALLOWLIST_PATH, _allowlist([entry]))
    _commit(repo, "activate on a side branch")
    _git(repo, "checkout", "main")
    _git(repo, "merge", "--no-ff", "-m", "merge the activation", "activation")
    live = activation.activated(repo)
    commit = live["gemini"].commit
    # whatever commit it picks, the entry and the record it names are both in that commit
    assert any(activation._same_entry(e, entry) for e in activation.entries_at(repo, commit))
    assert hashlib.sha256(
        activation.record_at(repo, commit, RECORD).encode("utf-8")).hexdigest() == entry["record_sha256"]
