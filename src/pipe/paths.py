"""Project paths. Everything is relative to the checkout unless overridden by env."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def fixtures_dir() -> Path:
    return Path(os.environ.get("PIPE_FIXTURES", ROOT / "fixtures"))


def var_dir() -> Path:
    return Path(os.environ.get("PIPE_VAR", ROOT / "var"))


def store_dir() -> Path:
    return Path(os.environ.get("PIPE_STORE", var_dir() / "store"))


def bundles_dir() -> Path:
    return Path(os.environ.get("PIPE_BUNDLES", var_dir() / "bundles"))


def briefs_dir() -> Path:
    return Path(os.environ.get("PIPE_BRIEFS", var_dir() / "briefs"))
