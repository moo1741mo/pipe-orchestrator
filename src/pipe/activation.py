"""Provider activation: the allowlist file, and the gate that binds it to the owner's record.

The only way to activate a provider is a commit that adds the owner's decision record and an
entry naming that record. Nothing here verifies who sent the message or who typed the commit:
that authority lives in the owner's own channel, and this module does not pretend to hold it.
What it proves is the binding. The activation commit is the commit that first introduced the
entry, derived from history rather than passed in; at that commit the record must exist, hash to
the value the entry carries, and contain the quoted decision; and the entry at HEAD must be the
same entry, so an activation cannot be quietly rewritten afterwards. A record edited after the
fact is reported as drift instead of silently widening an activation.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import paths

ALLOWLIST_PATH = "fixtures/provider_activation.json"

FIELDS = ("provider", "activated_on", "record_path", "record_sha256", "decision_quote")


class ActivationRefused(RuntimeError):
    """An entry that cannot be shown to be the owner's decision, or a dormant provider."""


@dataclass(frozen=True)
class Activation:
    provider: str
    activated_on: str
    record_path: str
    record_sha256: str
    decision_quote: str
    commit: str

    @classmethod
    def from_entry(cls, entry: dict[str, Any], commit: str) -> Activation:
        return cls(
            provider=str(entry["provider"]),
            activated_on=str(entry["activated_on"]),
            record_path=str(entry["record_path"]),
            record_sha256=str(entry["record_sha256"]),
            decision_quote=str(entry["decision_quote"]),
            commit=commit,
        )


def head_commit(root: Path) -> str:
    """The commit at the tip of the checkout the caller is working in."""
    return _git(root, "rev-parse", "HEAD").strip()


def record_text(root: Path, commit: str, path: str) -> str | None:
    """A committed file's bytes as that commit has them, or None when the commit lacks the path.

    The one reader the terms gate uses, kept here because this is the module the call-path
    inspection allows to run git: a second module reading history would be a second place to audit.
    """
    result = subprocess.run(["git", "-C", str(root), "show", f"{commit}:{path}"],
                            capture_output=True, text=True)
    if result.returncode != 0:
        return None
    return result.stdout


def _git(root: Path, *args: str) -> str:
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    if result.returncode != 0:
        raise ActivationRefused(result.stderr.strip() or f"git {args[0]} failed")
    return result.stdout


def _entry_dicts(text: str) -> list[dict[str, Any]]:
    data = json.loads(text) if text.strip() else {"entries": []}
    entries = data.get("entries", [])
    if not isinstance(entries, list):
        raise ActivationRefused("the allowlist entries are not a list")
    return [e for e in entries if isinstance(e, dict)]


def entries_at(root: Path, rev: str = "HEAD") -> list[dict[str, Any]]:
    """The allowlist as committed at ``rev``. A working-directory copy is never read."""
    text = _git(root, "show", f"{rev}:{ALLOWLIST_PATH}")
    return _entry_dicts(text)


def record_at(root: Path, rev: str, path: str) -> str:
    """The decision record as committed at ``rev``, never from the working directory."""
    return _git(root, "show", f"{rev}:{path}")


def _same_entry(a: dict[str, Any], b: dict[str, Any]) -> bool:
    return all(str(a.get(field)) == str(b.get(field)) for field in FIELDS)


def activation_commit(root: Path, entry: dict[str, Any]) -> str | None:
    """The commit that first introduced this entry, read from history.

    The newest-to-oldest walk returns the most recent introduction, so a provider removed and
    later activated again is bound to the later commit rather than to the first one.
    """
    log = _git(root, "log", "--format=%H", "--", ALLOWLIST_PATH).split()
    for commit in log:
        try:
            here = entries_at(root, commit)
        except ActivationRefused:
            continue
        if not any(_same_entry(e, entry) for e in here):
            continue
        parents = _git(root, "rev-list", "--parents", "-n", "1", commit).split()[1:]
        if not parents:
            return commit
        try:
            before = entries_at(root, parents[0])
        except ActivationRefused:
            before = []
        if not any(_same_entry(e, entry) for e in before):
            return commit
    return None


def validate(root: Path, entry: dict[str, Any]) -> Activation:
    """Prove the entry is bound to the owner's record, or refuse with the reason."""
    missing = [field for field in FIELDS if not str(entry.get(field) or "").strip()]
    if missing:
        raise ActivationRefused(f"the entry is missing {', '.join(missing)}")
    commit = activation_commit(root, entry)
    if commit is None:
        raise ActivationRefused(
            f"no commit introduces an activation entry for {entry.get('provider')!r}")
    if not any(_same_entry(e, entry) for e in entries_at(root, "HEAD")):
        raise ActivationRefused(
            f"the entry for {entry['provider']!r} was changed after its activation commit "
            f"{commit[:12]}; an activation is not rewritten, it is replaced by a new record")
    text = record_at(root, commit, str(entry["record_path"]))
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if digest != str(entry["record_sha256"]):
        raise ActivationRefused(
            f"the record at {commit[:12]} hashes to {digest[:12]}, not the value the entry "
            "carries")
    if str(entry["decision_quote"]) not in text:
        raise ActivationRefused(
            f"the quoted decision is not in {entry['record_path']} at {commit[:12]}")
    return Activation.from_entry(entry, commit)


def activated(root: Path) -> dict[str, Activation]:
    """Every provider whose entry validates. An invalid entry refuses rather than being skipped."""
    result: dict[str, Activation] = {}
    for entry in entries_at(root, "HEAD"):
        activation = validate(root, entry)
        result[activation.provider] = activation
    return result


def require_activated(root: Path, provider_id: str) -> Activation:
    """The router's gate. A provider that is implemented and configured but not activated here
    is dormant, and dormancy is not a reason to select something else."""
    live = activated(root)
    if provider_id not in live:
        raise ActivationRefused(
            f"provider {provider_id!r} is not activated; the allowlist holds "
            f"{sorted(live) or 'nothing'}")
    return live[provider_id]


def still_active(activation: Activation, root: Path | None = None) -> Activation:
    """Re-prove, at the moment of use, that this activation is still the committed one.

    A transport is constructed once and may be used later; a provider that was deactivated in
    between must not be dialled by an object that remembers it was once allowed. The check is the
    same one that authorised the call, run again: the entry must still validate at HEAD and it must
    still be the entry this activation was proved from, so a replaced record refuses the old
    transport rather than silently inheriting the new permission.
    """
    current = require_activated(root or paths.ROOT, activation.provider)
    if current.commit != activation.commit:
        raise ActivationRefused(
            f"provider {activation.provider!r} was activated again at {current.commit[:12]} "
            f"after {activation.commit[:12]}; this transport belongs to the earlier activation")
    return current


def record_drift(root: Path, entry: dict[str, Any]) -> bool:
    """True when the record at HEAD no longer matches the hash the activation carries."""
    try:
        text = _git(root, "show", f"HEAD:{entry['record_path']}")
    except ActivationRefused:
        return False
    return hashlib.sha256(text.encode("utf-8")).hexdigest() != str(entry["record_sha256"])
