"""Assemble a live gate plan for a real stage run, from the store and the approved predecessor.

Before this module, `stage_gates.plan_for_stage` had no production caller: every live plan was built by a
test holding the artifact bytes in its own hand. That makes a green gate evidence about a harness rather
than about the pipeline, and the milestone's own sample-batch row cannot be claimed on it. So this is the
assembly the runner's gate path uses outside the tests:

- the stage's own artifacts are the latest version of each artifact its attempts produced successfully;
- the predecessor stage's artifacts are read from the project's latest eligible versions below this stage's
  order, and only when that predecessor is **approved**. A stage that read an unapproved predecessor would
  be gating work nobody accepted, so the assembly refuses instead of silently omitting them;
- `plan_for_stage` then does what it already did: it reads the producers and any declared `/work/...`
  repository inputs, hashes them into the plan receipt, and fixes the expected set to the declared gates.

A plant is injected through `PlantOverride`, which names the file it replaces and says why. It is explicit
and it is returned in the plan's `plant` field, so the evidence can say a plant was injected and which file
it was, rather than a substituted artifact passing as production input. A run with no override is the
production path.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

import psycopg

from . import artifacts, db, live_gates, projects, stage_gates
from .store import ArtifactStore


@dataclass(frozen=True)
class PlantOverride:
    """A declared substitution: which file, what replaces it, and why."""

    path: str
    content: bytes
    reason: str

    def describe(self) -> str:
        return f'{self.path} ({len(self.content)} bytes): {self.reason}'


class PlanRefused(RuntimeError):
    """The plan cannot be assembled for this stage, and guessing would be worse than refusing."""


def _stage_ord(conn: psycopg.Connection, stage: dict[str, Any]) -> int:
    row = db.q1(conn, 'SELECT ord FROM stage_def WHERE key = %s', (stage['stage_key'],))
    if row is None:
        raise PlanRefused(f'stage {stage["stage_key"]!r} has no definition row, so its order is unknown')
    return int(row['ord'])


def _own_artifacts(conn: psycopg.Connection, store: ArtifactStore,
                   stage: dict[str, Any]) -> dict[str, tuple[bytes, str, str]]:
    rows = db.q(
        conn,
        """
        SELECT DISTINCT ON (a.id) v.id AS version_id, v.storage_ref, v.content_hash, a.logical_name
          FROM artifact_version v
          JOIN artifact a ON a.id = v.artifact_id
          JOIN attempt at ON at.id = v.produced_by_attempt_id
         WHERE at.stage_id = %s AND at.status = 'ok'
         ORDER BY a.id, v.version_no DESC
        """,
        (stage['id'],),
    )
    return {row['logical_name']: (store.get(row['storage_ref']).encode('utf-8'), row['version_id'],
                                 row['content_hash']) for row in rows}


def _predecessor_artifacts(conn: psycopg.Connection, store: ArtifactStore,
                           stage: dict[str, Any], ord_value: int) -> dict[str, tuple[bytes, str, str]]:
    if ord_value <= 1:
        return {}
    previous = db.q1(
        conn,
        """
        SELECT s.* FROM stage s JOIN stage_def sd ON sd.key = s.stage_key
         WHERE s.project_id = %s AND sd.ord = %s
        """,
        (stage['project_id'], ord_value - 1),
    )
    if previous is None:
        raise PlanRefused(f'stage {stage["stage_key"]!r} has no predecessor row, so its inputs are unknown')
    if previous['state'] != 'approved':
        raise PlanRefused(
            f'predecessor {previous["stage_key"]!r} is {previous["state"]}, not approved: a stage may not '
            f'gate work built on artifacts nobody accepted')
    rows = artifacts.latest_project_versions(conn, stage['project_id'], stage_ord_max=ord_value)
    # Scope is checked before any byte is read: the store is shared, so a row from another project is
    # refused rather than served, and refusing first means a cross-project read cannot even open the file.
    for row in rows:
        if row['project_id'] != stage['project_id']:
            raise PlanRefused(f'artifact {row["logical_name"]!r} belongs to another project')
    return {row['logical_name']: (store.get(row['storage_ref']).encode('utf-8'), row['id'],
                                  row['content_hash']) for row in rows}


def plan_for_attempt(conn: psycopg.Connection, store: ArtifactStore, stage: dict[str, Any], *,
                     tool_version: str, override: PlantOverride | None = None) -> live_gates.GatePlan:
    """The live plan for one stage attempt, with the plant, if any, named rather than hidden."""
    ord_value = _stage_ord(conn, stage)
    read: dict[str, tuple[bytes, str, str]] = _predecessor_artifacts(conn, store, stage, ord_value)
    read.update(_own_artifacts(conn, store, stage))
    if not read:
        raise PlanRefused(f'stage {stage["stage_key"]!r} has produced no artifact, so there is nothing for '
                          f'its gates to judge')
    files = {name: content for name, (content, _, _) in read.items()}
    sources = tuple(sorted((name, version_id, content_hash)
                           for name, (_, version_id, content_hash) in read.items()))
    plan = replace(stage_gates.plan_for_stage(stage['stage_key'], files, tool_version=tool_version),
                   sources=sources)
    if override is None:
        return plan
    known = dict(plan.files)
    if override.path not in known:
        raise PlanRefused(f'the plant names {override.path!r}, which is not an input of this plan '
                          f'({", ".join(sorted(known))})')
    known[override.path] = override.content
    return replace(plan, files=tuple(sorted(known.items())), plant=override.describe())
