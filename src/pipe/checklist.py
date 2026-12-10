"""Checklist coverage: a stage answers the catalog's items, with cited evidence.

The catalog says which checklist items a stage must answer (``checklists`` in the catalog, 14 for
requirements and so on). The author returns them in its JSON. An empty list used to satisfy the
output schema - ``checklist`` was required as a key, not one entry per item - and no gate read the
result, so a submission that answered none of them reached review with every item printed as
MISSING and no gate red. The bundle was honest and the pipeline was silent.

This module is the reader the gate loop was missing: it says which required items are unfilled or
carry no evidence, so the loop can repair before the stage reaches review. It never fills an item
in: the evidence is the author's claim, and a checklist written by the orchestrator would be a
claim about work the orchestrator did not do.
"""
from __future__ import annotations

from typing import Any

import psycopg

from . import bundles
from .store import ArtifactStore


def expected(catalog: dict[str, Any], stage_key: str) -> list[dict[str, Any]]:
    return list(catalog.get("checklists", {}).get(stage_key, []))


def gaps(conn: psycopg.Connection, store: ArtifactStore, stage: dict[str, Any],
         catalog: dict[str, Any]) -> list[str]:
    """The required items this submission left out, or answered with no evidence.

    Empty when the stage has no checklist or every required item is answered with something cited.
    """
    items = expected(catalog, stage["stage_key"])
    if not items:
        return []
    output = bundles._agent_output(conn, store, stage)
    filled = {str(entry.get("id")): entry for entry in output.get("checklist", [])
              if isinstance(entry, dict)}
    found: list[str] = []
    for item in items:
        entry = filled.get(item["id"])
        if entry is None:
            found.append(f"{item['id']} {item['text']}: no entry")
        elif not str(entry.get("evidence") or "").strip():
            found.append(f"{item['id']} {item['text']}: no cited evidence")
    return found
