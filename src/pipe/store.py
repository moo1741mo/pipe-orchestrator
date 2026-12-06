"""Content-addressed artifact storage.

Artifact bytes are written once under ``<root>/<aa>/<sha256>`` and never modified.
The database row points at them with ``storage_ref``; the hash is the identity.
"""
from __future__ import annotations

import os
from pathlib import Path

from .hashing import sha256_text


class StoreError(RuntimeError):
    pass


class ArtifactStore:
    def __init__(self, root: str | os.PathLike[str]) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def put(self, content: str) -> tuple[str, str]:
        """Store content and return ``(content_hash, storage_ref)``."""
        normalised = content.replace("\r\n", "\n").replace("\r", "\n")
        digest = sha256_text(normalised)
        rel = Path(digest[:2]) / digest
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            tmp = path.with_name(path.name + f".tmp{os.getpid()}")
            tmp.write_text(normalised, encoding="utf-8")
            os.replace(tmp, path)
        return digest, f"store:{rel.as_posix()}"

    def path_for(self, ref: str) -> Path:
        if not ref.startswith("store:"):
            raise StoreError(f"not a store reference: {ref}")
        candidate = (self.root / ref[len("store:") :]).resolve()
        root = self.root.resolve()
        if root != candidate and root not in candidate.parents:
            raise StoreError(f"store reference escapes the store root: {ref}")
        return candidate

    def get(self, ref: str) -> str:
        path = self.path_for(ref)
        if not path.exists():
            raise StoreError(f"missing stored content for {ref}")
        return path.read_text(encoding="utf-8")
