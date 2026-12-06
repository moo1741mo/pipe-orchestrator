"""D-38: the dependency carve-out lifts manifests and nothing else, and no stage reaches it.

The verdict's remaining points on D-38 were that the dependency carve-out named a stage the
catalog does not define, and that if that stage existed it could also edit conftest.py,
pytest.ini and setup.cfg. Both are answered here: the carve-out no longer covers test
configuration, and a test fails the day the stage is added to the catalog, so the carve-out
is reviewed rather than inherited.
"""
from __future__ import annotations

import json

from pipe import paths, protected


def _catalog_stages() -> set[str]:
    catalog = json.loads((paths.fixtures_dir() / "catalog.json").read_text())
    return {gate["stage_key"] for gate in catalog["gates"]}


def test_no_stage_in_the_catalog_can_reach_the_dependency_carve_out():
    """The carve-out names a step release 1 does not have, so it is unreachable, not loose.

    When the dependency step is added to the catalog this test fails, and the carve-out
    gets looked at by whoever adds it instead of being inherited by default.
    """
    assert protected.DEPENDENCY_OWNER_STAGE not in _catalog_stages()


def test_the_dependency_carve_out_does_not_cover_test_configuration():
    """A dependency step may add a package; it may not switch a test off (D-38)."""
    lifted = set(protected.DEPENDENCY_PROTECTED_PATHS)
    for path in ("conftest.py", "pytest.ini", "setup.cfg"):
        assert path not in lifted, path
    for manifest in ("pyproject.toml", "package.json", "poetry.lock"):
        assert manifest in lifted, manifest


def test_under_the_dependency_stage_test_configuration_is_still_protected(conn, project):
    """Asked of the check itself, with the stage the carve-out names."""
    violations = protected.check_project(
        conn, project,
        [{"path": "conftest.py", "content": ""}, {"path": "pytest.ini", "content": ""},
         {"path": "setup.cfg", "content": ""}],
        stage_key=protected.DEPENDENCY_OWNER_STAGE)
    refused = {v.path for v in violations if v.rule == "PROTECTED-PATH"}
    assert refused == {"conftest.py", "pytest.ini", "setup.cfg"}
