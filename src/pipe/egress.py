"""The hosts a confidential worker may reach, the citation for each, and the refusal otherwise.

The allowlist is generated from the registry rather than typed by hand: a host gets into it only
because a provider row whose recorded data classes include ``confidential`` names an implemented
adapter, and the host is read from that adapter's endpoint. That is what makes "only hosts of
providers cleared for confidential" a fact about the data rather than a claim about the file, and it
is why the generator refuses rather than skips when a cleared provider has no host to derive: a
provider cleared for confidential material that cannot say where it sends it is a row nobody can
check.

Every entry carries its own citation: the provider row, the endpoint it was read from, the adapter
that dials it, and the terms row that cleared the provider together with the record that row cites.
An entry nobody can trace back to a row and a record is a host somebody typed.

The load is default-deny in three ways. A missing file, a malformed file, or a file whose hosts are
not a list of bare lowercase hostnames is refused rather than treated as an empty or partial
allowlist. An empty list refuses every confidential call. And the match is exact: a trailing dot, a
subdomain of an allowed host, a different case, an IP literal, a port or a wildcard is a different
string and is refused. Folding any of those into the allowed spelling would widen the boundary to
spellings nobody wrote down, which is the one thing an allowlist must not do.

The check happens in the transport, before a socket exists, and a refusal is raised as
``EgressRefused`` so it is classified and recorded like any other refusal rather than disappearing
as an exception nobody wrote down.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from . import db, paths
from .pgvalues import data_classes

# A bare lowercase hostname: labels of letters, digits and hyphens, separated by dots, no trailing
# dot, no port, no scheme, no wildcard. A host that does not match is refused at load, not at use.
_HOST = re.compile(r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}$")
# Four dot-separated numbers, or a bracketed IPv6 literal: an address is not a hostname, and an
# allowlist entry that is an address would pin the boundary to whatever resolves there today.
_IPV4 = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}$")


class EgressRefused(RuntimeError):
    """A destination the confidential worker is not allowed to reach.

    ``host`` and ``reason`` are the two facts a reviewer needs and the two a record has to carry:
    which host was asked for and why it was refused, not only that something was.
    """

    def __init__(self, host: str, reason: str, *, allowlist_sha256: str | None = None) -> None:
        super().__init__(reason)
        self.host = host
        self.reason = reason
        self.allowlist_sha256 = allowlist_sha256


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


def endpoint_of(provider_id: str) -> str | None:
    from . import adapters

    adapter = adapters.IMPLEMENTED.get(provider_id)
    endpoint = getattr(adapter, "endpoint", None) if adapter is not None else None
    return str(endpoint) if endpoint else None


def adapter_name(provider_id: str) -> str | None:
    from . import adapters

    adapter = adapters.IMPLEMENTED.get(provider_id)
    if adapter is None:
        return None
    target = adapter if isinstance(adapter, type) else type(adapter)
    return f"{target.__module__}.{target.__name__}"


def host_of_url(url: str) -> str:
    """The host in a URL, parsed here rather than with a URL library.

    The call-path inspection treats an import of ``urllib`` as the network reaching a second module,
    and it is right to be blunt about that: this module never dials anything, and the cheapest way to
    keep the inspection's claim true is not to import a URL parser for one field.
    """
    rest = url.split("://", 1)[-1]
    authority = rest.split("/", 1)[0]
    return authority.rsplit("@", 1)[-1].split(":", 1)[0]


def is_loopback(host: str) -> bool:
    """Whether a destination is this machine, which is not egress.

    A loopback destination cannot leave the machine, so it cannot carry confidential data to a
    third party, and a rule that refuses it refuses the one destination that is safe by
    construction: a local sidecar, a local proxy, a health endpoint. Loopback is therefore not
    subject to the confidential allowlist and not subject to the port rule that exists to catch a
    URL we did not build, because a local server is reached at an ephemeral port by definition.
    Everything that is not loopback keeps both checks.
    """
    name = host.strip().lower().strip("[]")
    if name == "localhost" or name.endswith(".localhost"):
        return True
    if name in ("::1", "0:0:0:0:0:0:0:1"):
        return True
    parts = name.split(".")
    if len(parts) == 4 and all(part.isdigit() for part in parts):
        return int(parts[0]) == 127
    return False


def port_in_url(url: str) -> str | None:
    """The port an authority names explicitly, or None when it names none.

    Every URL this pipeline builds comes from an adapter's endpoint and names no port. A URL that
    does name one did not come from our code, and normalising it into the host we expected is the
    permissive reading of that: ``https://api.example.invalid:8443`` would become the allowed host and the
    port would vanish. The caller refuses instead, and this function exists so the refusal can say
    which port it saw.
    """
    rest = url.split("://", 1)[-1]
    authority = rest.split("/", 1)[0].rsplit("@", 1)[-1]
    if authority.startswith("["):
        closing = authority.find("]")
        if closing == -1:
            return None
        remainder = authority[closing + 1:]
        return remainder[1:] if remainder.startswith(":") else None
    if ":" not in authority:
        return None
    return authority.rsplit(":", 1)[1] or None


def _citation(conn: Any, provider_id: str) -> dict[str, Any]:
    """The row and the record that cleared this provider for confidential material."""
    row = db.q1(
        conn,
        """
        SELECT id, record_path, record_commit, owner_review_ref, owner_reviewed_on, terms_url
          FROM provider_terms
         WHERE provider_id = %s AND superseded_on IS NULL
         ORDER BY reviewed_on DESC LIMIT 1
        """,
        (provider_id,),
    )
    if row is None:
        return {"terms_row": None,
                "note": "no current terms row for this provider, so the entry cites nothing"}
    return {
        "terms_row": str(row["id"]),
        "record_path": row["record_path"],
        "record_commit": row["record_commit"],
        "owner_review_ref": row["owner_review_ref"],
        "owner_reviewed_on": (row["owner_reviewed_on"].isoformat()
                              if row["owner_reviewed_on"] is not None else None),
        "terms_url": row["terms_url"],
    }


def render(conn: Any) -> dict[str, Any]:
    """The allowlist for the registry as it stands, one cited entry per cleared provider."""
    rows = db.q(conn, "SELECT id, allowed_data_classes FROM provider ORDER BY id")
    providers: dict[str, str] = {}
    entries: list[dict[str, Any]] = []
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
        entries.append({
            "provider": str(row["id"]),
            "host": host,
            "endpoint": endpoint_of(str(row["id"])),
            "adapter": adapter_name(str(row["id"])),
            "cleared_by": _citation(conn, str(row["id"])),
        })
    return {
        "note": ("generated from the registry: one cited entry per provider whose recorded data "
                 "classes include confidential, with the host read from the adapter that dials it. "
                 "An empty list means no provider is cleared for confidential, which is a state, "
                 "not a missing file."),
        "hosts": sorted(set(providers.values())),
        "providers": providers,
        "entries": entries,
    }


def write(conn: Any, root: Path | None = None) -> dict[str, Any]:
    rendered = render(conn)
    path = allowlist_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rendered, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return rendered


def _entry_problem(host: Any) -> str | None:
    """Why an allowlist entry is not a bare lowercase hostname, or None when it is one."""
    if not isinstance(host, str) or not host:
        return "an entry that is not a non-empty string"
    if host != host.strip():
        return "an entry with surrounding whitespace"
    if host.endswith("."):
        return "an entry with a trailing dot"
    if host != host.lower():
        return "an entry that is not lowercase"
    if "*" in host:
        return "an entry with a wildcard"
    if "/" in host:
        return "an entry with a path or scheme"
    if ":" in host:
        return "an entry with a port"
    if _IPV4.match(host) or host.startswith("["):
        return "an entry that is an IP address rather than a hostname"
    if not _HOST.match(host):
        return "an entry that is not a bare hostname"
    return None


def load(root: Path | None = None) -> dict[str, Any]:
    """The allowlist, or a refusal. A file that cannot be read as one is not permission to dial."""
    path = allowlist_path(root)
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError as missing:
        raise EgressRefused(
            "", f"no egress allowlist at {path}: a confidential worker without one has no "
                "cleared destination, and a missing file is not permission to dial") from missing
    try:
        loaded = json.loads(raw)
    except json.JSONDecodeError as broken:
        raise EgressRefused(
            "", f"the egress allowlist at {path} is not readable JSON ({broken.msg} at line "
                f"{broken.lineno}), so nothing can be allowed from it") from broken
    if not isinstance(loaded, dict):
        raise EgressRefused("", f"the egress allowlist at {path} is not an object")
    hosts = loaded.get("hosts")
    if not isinstance(hosts, list):
        raise EgressRefused(
            "", f"the egress allowlist at {path} has no list of hosts, and an allowlist that "
                "cannot say what it allows is refused rather than read as empty")
    for host in hosts:
        problem = _entry_problem(host)
        if problem is not None:
            raise EgressRefused(
                str(host), f"the egress allowlist at {path} contains {problem} ({host!r}); an "
                "entry has to be a bare lowercase hostname so the match at use cannot be a guess")
    return loaded


def sha256(root: Path | None = None) -> str:
    return hashlib.sha256(allowlist_path(root).read_bytes()).hexdigest()


def lookalike(host: str, allowed: list[str]) -> str | None:
    """Which shape of lookalike a refused host is, when it is one. Named so the record says it."""
    folded = host.lower()
    for entry in allowed:
        if host.endswith(".") and host[:-1] == entry:
            return "a trailing dot on an allowed host"
        if folded == entry.lower() and host != entry:
            return "an allowed host in a different case"
        if host.endswith("." + entry):
            return "a subdomain of an allowed host"
        if host.startswith(entry + "."):
            return "an allowed host with labels appended"
        if entry.endswith("." + host):
            return "a parent domain of an allowed host"
    if _IPV4.match(host) or host.startswith("["):
        return "an IP address rather than a hostname"
    if "*" in host:
        return "a wildcard"
    if ":" in host:
        return "a host with a port"
    return None


def check(host: str, *, data_class: str, root: Path | None = None) -> None:
    """Refuse a host that is not on the allowlist, before any connection is made.

    Only confidential material is restricted this way: the allowlist is the set of hosts cleared
    for confidential data, so applying it to a synthetic call would say something false about what
    it proves. What binds every call, confidential or not, is the transport's single destination.
    """
    if data_class != "confidential" or is_loopback(host):
        return
    allowlist = load(root)
    digest = sha256(root)
    hosts = [str(entry) for entry in allowlist.get("hosts") or []]
    if host in hosts:
        return
    shape = lookalike(host, hosts)
    detail = f" ({shape})" if shape else ""
    raise EgressRefused(
        host,
        f"host {host!r}{detail} is not on the confidential egress allowlist "
        f"({', '.join(hosts) if hosts else 'empty: no provider is cleared for confidential data'}); "
        "the call is refused before any connection is made",
        allowlist_sha256=digest)
