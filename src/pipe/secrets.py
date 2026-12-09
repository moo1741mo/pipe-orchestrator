"""Where a provider credential comes from, in one place (M2 step 10).

The environment is the authority. An operator, a scheduler or a container sets
``<PROVIDER>_API_KEY`` and the adapter reads it with ``os.environ``. The vault is the record of which
key exists and who holds it; it is not a runtime source, because nothing in this build can read
a stored secret back out.

For a local run there is one more source, and it is a file: ``var/secrets/<name>.env``, holding
one ``NAME=value`` line. That directory is covered by the ``var/`` line in ``.gitignore``, so a
key can sit on a developer's machine without ever entering the tree, a bundle or an evidence
file. The environment wins when both are present, so a deployment sets the variable and the file
is only a convenience for a workstation.

Nothing here logs, prints or returns a credential to a caller that did not ask for it by name,
and nothing here writes one.
"""
from __future__ import annotations

import os
from pathlib import Path

from . import paths

SECRETS_DIR = "var/secrets"


def secrets_dir(root: Path | None = None) -> Path:
    """The directory a local secrets file lives in. Gitignored, never committed."""
    return Path(root or paths.ROOT) / SECRETS_DIR


def path_for(name: str, root: Path | None = None) -> Path:
    """The file that would hold ``name``: ``var/secrets/<lowercased name>.env``."""
    return secrets_dir(root) / f"{name.lower()}.env"


def read_file(name: str, root: Path | None = None) -> str | None:
    """The value of ``name`` from the gitignored secrets file, or ``None``.

    A missing file, a missing key and an empty value are all ``None``: an absent credential is
    not an empty one, so a caller cannot mistake "nothing was configured" for "configured empty".
    """
    file = path_for(name, root)
    if not file.is_file():
        return None
    for line in file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        if key.strip() == name:
            return value.strip().strip('"').strip("'") or None
    return None


def credential(name: str, root: Path | None = None) -> str | None:
    """The credential for ``name``: the environment first, then the local secrets file."""
    value = os.environ.get(name)
    if value:
        return value
    return read_file(name, root)
