"""The hosts a confidential worker may reach, and the refusal when it names another.

The allowlist is generated from the registry rather than typed by hand: a host gets into it only
because a provider row whose recorded data classes include ``confidential`` names an implemented
adapter, and the host is read from that adapter's endpoint. That is what makes "only hosts of
providers cleared for confidential" a fact about the data rather than a claim about the file, and
it is why the generator refuses rather than skips when a cleared provider has no host to derive:
a provider cleared for confidential material that cannot say where it sends it is a row nobody can
check.

Today no provider in the registry is cleared for confidential, so the allowlist is empty and a
confidential worker may reach nothing. That is the honest state and it is printed as it is; the
file is not padded with the hosts of providers that are not cleared, and no code path falls back to
"no allowlist means no restriction".

The check happens in the transport, before a socket exists, and a refusal is raised as
``EgressRefused`` so it is classified and recorded like any other refusal rather than disappearing
as an exception nobody wrote down.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from . import db, paths


class EgressRefused(RuntimeError):
    """A destination the confidential worker is not allowed to reach.

    ``host`` and ``reason`` are the two facts a reviewer needs and the two a log line has to carry:
    the record says which host was asked for and why it was refused, not only that something was.
    """

    def __init__(self, host: str, reason: str, *, allowlist_sha256: str | None = None) -> None:
        super().__init__(reason)
        self.host = host
        self.reason = reason
        self.allowlist_sha256 = allowlist_sha256


def data_classes(value: Any) -> list[str]:
    """A provider's allowed data classes as a list, however the driver hands them over.

    The enum array arrives as its text form (``{synthetic,public}``) in this build, and comparing a
    data class against that string is a substring test rather than a membership test: it would
    answer yes for a name that is merely part of an allowed one. The list is parsed here so the
    check below is membership and not text.
    """
    if value is None:
        return []
    if isinstance(value, str):
        return [part for part in value.strip("{}").split(",") if part]
    return [str(part) for part in value]


def allowlist_path(root: Path | None = None) -> Path:
    return (root or paths.ROOT) / "fixtures" / "egress_allowlist.json"


def host_of(provider_id: str) -> str | None:
    """The host a provider dials, read from the adapter that dials it. None when it dials none."""
    from . import adapters

    adapter = adapters.IMPLEMENTED.get(provider_id)
    endpoint = getattr(adapter, "endpoint", None) if adapter is not None else None
    if not endpoint:
        return None
    return host_of_url(str(endpoint))


def host_of_url(url: str) -> str:
    """The host in a URL, parsed here rather than with a URL library.

    The call-path inspection treats an import of ``urllib`` as the network reaching a second module,
    and it is right to be blunt about that: this module never dials anything, and the cheapest way to
    keep the inspection's claim true is not to import a URL parser for one field.
    """
    rest = url.split("://", 1)[-1]
    authority = rest.split("/", 1)[0]
    return authority.rsplit("@", 1)[-1].split(":", 1)[0]


def render(conn: Any) -> dict[str, Any]:
    """The allowlist for the registry as it stands, one entry per cleared provider."""
    rows = db.q(conn, "SELECT id, allowed_data_classes FROM provider ORDER BY id")
    providers: dict[str, str] = {}
    for row in rows:
        if "confidential" not in data_classes(row["allowed_data_classes"]):
            continue
        host = host_of(str(row["id"]))
        if host is None:
            raise EgressRefused(
                "",
                f"provider {row['id']!r} is cleared for confidential data and this build has no "
                "endpoint to derive a host from, so no allowlist can be written for it: a cleared "
                "provider that cannot name where it sends data is refused rather than omitted")
        providers[str(row["id"])] = host
    return {
        "note": ("generated from the registry: one entry per provider whose recorded data classes "
                 "include confidential, with the host read from the adapter that dials it. An "
                 "empty list means no provider is cleared for confidential, which is a state, not "
                 "a missing file."),
        "hosts": sorted(set(providers.values())),
        "providers": providers,
    }


def write(conn: Any, root: Path | None = None) -> dict[str, Any]:
    rendered = render(conn)
    path = allowlist_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rendered, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return rendered


def load(root: Path | None = None) -> dict[str, Any]:
    path = allowlist_path(root)
    try:
        loaded: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        return loaded
    except FileNotFoundError as missing:
        raise EgressRefused(
            "", f"no egress allowlist at {path}: a confidential worker without one has no "
                "cleared destination, and a missing file is not permission to dial") from missing


def sha256(root: Path | None = None) -> str:
    return hashlib.sha256(allowlist_path(root).read_bytes()).hexdigest()


def check(host: str, *, data_class: str, root: Path | None = None) -> None:
    """Refuse a host that is not on the allowlist, before any connection is made.

    Only confidential material is restricted this way: the allowlist is the set of hosts cleared
    for confidential data, so applying it to a synthetic call would say something false about what
    it proves. What binds every call, confidential or not, is the transport's single destination.
    """
    if data_class != "confidential":
        return
    allowlist = load(root)
    digest = sha256(root)
    hosts = list(allowlist.get("hosts") or [])
    if host in hosts:
        return
    raise EgressRefused(
        host,
        f"host {host!r} is not on the confidential egress allowlist "
        f"({', '.join(hosts) if hosts else 'empty: no provider is cleared for confidential data'}); "
        "the call is refused before any connection is made",
        allowlist_sha256=digest)
