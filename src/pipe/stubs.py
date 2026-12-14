"""Stub agents and stub gate results.

M1 replaces the author, critic and gate runner with fixtures: canned artifacts, a
scripted review verdict and recorded gate output. The orchestrator cannot tell the
difference, which is the point: M2 swaps the stub for the router and M3 swaps the
stub gate runner for the sandboxed one, without touching the state machine.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

from . import paths


class StubAgents:
    def __init__(self, fixtures: str | Path | None = None) -> None:
        self.fixtures = Path(fixtures) if fixtures else paths.fixtures_dir()
        self.stubs = self.fixtures / "stubs"
        self.scenarios = cast(dict[str, Any],
                             json.loads((self.stubs / "scenarios.json").read_text(encoding="utf-8")))

    def _stage_dir(self, stage_key: str) -> Path:
        return self.stubs / stage_key

    def _read_files(self, directory: Path, names: list[str]) -> list[dict[str, str]]:
        return [{"path": name, "content": (directory / name).read_text(encoding="utf-8")} for name in names]

    def author_output(self, stage_key: str) -> dict[str, Any]:
        directory = self._stage_dir(stage_key)
        spec = cast(dict[str, Any], json.loads((directory / "output.json").read_text(encoding="utf-8")))
        return {
            "files": self._read_files(directory / "files", spec["files"]),
            "checklist": spec.get("checklist", []),
            "assumptions": spec.get("assumptions", []),
            "asks": spec.get("asks", []),
            "contract_issues": spec.get("contract_issues", []),
        }

    def critic_output(self, stage_key: str) -> dict[str, Any] | None:
        """The critic's report payload for a stage, or None where the stage has no critic."""
        path = self._stage_dir(stage_key) / 'critic_report.json'
        if not path.is_file():
            return None
        return cast(dict[str, Any], json.loads(path.read_text(encoding='utf-8')))

    def repair_output(self, stage_key: str, defects: list[dict[str, Any]]) -> dict[str, Any]:
        directory = self._stage_dir(stage_key)
        spec = cast(dict[str, Any], json.loads((directory / "output.json").read_text(encoding="utf-8")))
        if (directory / "repair").is_dir():
            files = self._read_files(directory / "repair", spec.get("repair_files", spec["files"]))
        else:
            files = self._read_files(directory / "files", spec["files"])
        change_log = spec.get("repair_change_log")
        if not change_log:
            change_log = {
                defect["id"]: {
                    "status": "fixed",
                    "change": "stub: artifact regenerated for the repair round",
                    "verification": "gates re-run on the new version",
                }
                for defect in defects
            }
        # D-43: REPAIR_ROLE specifies a list of entries, each carrying its own id. The
        # stub used to answer with a map keyed by id, which no agent following the prompt
        # would produce, so the runner's parsing was never exercised against the shape.
        entries = [{"id": defect_id, **entry} for defect_id, entry in change_log.items()]
        return {
            "files": files,
            "checklist": spec.get("repair_checklist", spec.get("checklist", [])),
            "assumptions": spec.get("assumptions", []),
            "asks": spec.get("asks", []),
            "contract_issues": [],
            "change_log": entries,
        }

    def review_script(self, stage_key: str) -> list[dict[str, Any]]:
        stages = cast(dict[str, Any], self.scenarios["stages"])
        return cast(list[dict[str, Any]], stages.get(stage_key, {}).get("reviews", [{"verdict": "pass"}]))

    def gate_scenario(self, stage_key: str, index: int) -> dict[str, Any]:
        stages = cast(dict[str, Any], self.scenarios["stages"])
        scenarios = cast(list[dict[str, Any]], stages.get(stage_key, {}).get("gate_scenarios", [{}]))
        if index < len(scenarios):
            return scenarios[index]
        return {}
