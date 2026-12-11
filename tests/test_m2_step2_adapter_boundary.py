"""M2 step 2: the router depends on the adapter interface, and provider code stays behind it.

Two claims from the plan's step 2 that nothing else in the suite holds:

- The router imports cleanly with the adapter package emptied. That is the mechanical form of
  "the router depends only on the interface": if a concrete adapter were imported anywhere in the
  router's import graph, emptying the package would make that import fail.
- No provider's name appears in orchestration code. Provider names belong in the adapters package
  and in data (the registry and the activation allowlist), never in the modules that orchestrate.

Both are checked by making the guard fail first, on a planted violation, and only then letting it
pass on the tree.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# The names a reader would recognise as providers. Kept as data here so the scan below can say
# which name it found, rather than only that it found one.
PROVIDER_NAMES = ("groq", "gemini", "openrouter")

# The import is done in a fresh interpreter with the adapter package present but empty, so no
# adapter module can be found. `pipe.router` must still import.
EMPTIED_PACKAGE_IMPORT = """
import sys, types
pkg = types.ModuleType("pipe.adapters")
pkg.__path__ = []
sys.modules["pipe.adapters"] = pkg
import pipe.router
print("imported")
"""


def test_the_router_imports_with_the_adapter_package_emptied() -> None:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT / "src")
    result = subprocess.run(
        [sys.executable, "-c", EMPTIED_PACKAGE_IMPORT],
        capture_output=True, text=True, env=env, cwd=str(ROOT))
    assert result.returncode == 0, (
        "pipe.router did not import with the adapter package emptied, so it reaches a concrete "
        f"adapter instead of the interface:\n{result.stderr}")
    assert "imported" in result.stdout


def test_no_provider_name_appears_in_orchestration_code() -> None:
    """src/pipe/*.py are the orchestration modules; adapters/ and data carry the provider names."""
    offenders: dict[str, list[str]] = {}
    for path in sorted((ROOT / "src" / "pipe").glob("*.py")):
        text = path.read_text(encoding="utf-8").lower()
        found = [name for name in PROVIDER_NAMES if name in text]
        if found:
            offenders[path.name] = found
    assert not offenders, (
        "provider names appear in orchestration code, where a provider change would mean editing "
        f"the orchestrator: {offenders}")
