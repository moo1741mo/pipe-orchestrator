"""Assemble a live gate plan for a real stage run, from the store and the approved upstream stages.

Before this module, `stage_gates.plan_for_stage` had no production caller: every live plan was built by a
test holding the artifact bytes in its own hand, which is a hand-assembled plan and fails cross-cutting
requirement 1. This is the assembly the runner's gate path uses outside the tests.

What it does, and why each rule is a refusal rather than a convenience:

- It reads the stage's own artifacts (the latest successful version of each) and the latest eligible version
  of every artifact from **every** stage below this one, not just the immediate predecessor. Later stages
  legitimately need earlier artifacts - design needs requirements, integration will need the contract - so
  scoping the read to one stage would break the thing the assembly exists for. Because the read covers every
  upstream stage, the approval check covers every upstream stage too: a single unapproved upstream stage
  refuses the plan, naming it. Checking only the immediate predecessor would let a third stage gate work
  built on an unapproved first one, and no M4 stage can show that because M4 has two.
- The read is scoped to the project. The store is shared, so a row from another project is refused before
  any byte of it is read.
- A logical name that appears twice, or a stage artifact that shadows an upstream artifact of the same name,
  refuses the plan and names both. A silent drop of an input is the failure mode this milestone keeps
  removing.
- A plant is injected only through `PlantOverride`, which names the file it replaces and why. The plan's
  `sources` then names the bytes actually judged - the plant, with the plant's hash - and `overrides`
  records the production version and hash that would have been used, so a reader can take neither a plant
  run for a production one nor the production version out of the record.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, replace
from typing import Any

import psycopg

from . import artifacts, db, live_gates, stage_gates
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


def _gate_read_paths(stage_key: str) -> set[str]:
    """The paths this stage's declared gates name inside their work dir."""
    paths: set[str] = set()
    for gate in stage_gates.declared_gates(stage_key):
        for argument in gate['command']:
            if argument.startswith('/work/'):
                paths.add(argument[len('/work/'):])
    return paths


def _is_read_by_a_gate(path: str, read_paths: set[str]) -> bool:
    """True when a gate reads this file, directly or as a member of a directory it is given."""
    return any(path == candidate or path.startswith(candidate + '/') for candidate in read_paths)


def work_path(logical_name: str) -> str:
    """The path a gate reads inside its work dir.

    The runner names an artifact ``f"{stage_key}/{declared_path}"``, so the first segment is the stage
    namespace and the rest is the path the producing agent declared - which is the path the gates name.
    """
    head, sep, rest = logical_name.partition('/')
    return rest if sep and rest else logical_name


def _stage_ord(conn: psycopg.Connection, stage: dict[str, Any]) -> int:
    row = db.q1(conn, 'SELECT ord FROM stage_def WHERE key = %s', (stage['stage_key'],))
    if row is None:
        raise PlanRefused(f'stage {stage["stage_key"]!r} has no definition row, so its order is unknown')
    return int(row['ord'])


def _upstream_stages(conn: psycopg.Connection, stage: dict[str, Any],
                     ord_value: int) -> list[dict[str, Any]]:
    """Every stage of this project below this one, in order, with the state each is in."""
    rows = db.q(
        conn,
        """
        SELECT s.*, sd.ord FROM stage s JOIN stage_def sd ON sd.key = s.stage_key
         WHERE s.project_id = %s AND sd.ord < %s
         ORDER BY sd.ord
        """,
        (stage['project_id'], ord_value),
    )
    if not rows:
        return []
    unapproved = [row for row in rows if row['state'] != 'approved']
    if unapproved:
        names = ', '.join(f'{row["stage_key"]} is {row["state"]}' for row in unapproved)
        raise PlanRefused(
            f'stage {stage["stage_key"]!r} may not gate work built on upstream artifacts nobody accepted: '
            f'{names}')
    return rows


def _own_artifacts(conn: psycopg.Connection, store: ArtifactStore,
                   stage: dict[str, Any]) -> dict[str, dict[str, Any]]:
    rows = db.q(
        conn,
        """
        SELECT DISTINCT ON (a.id) v.id AS version_id, v.storage_ref, v.content_hash, a.logical_name,
               v.version_no
          FROM artifact_version v
          JOIN artifact a ON a.id = v.artifact_id
          JOIN attempt at ON at.id = v.produced_by_attempt_id
         WHERE at.stage_id = %s AND at.status = 'ok'
         ORDER BY a.id, v.version_no DESC
        """,
        (stage['id'],),
    )
    # Duplicates are refused before any content is read: the refusal is about the record, and reading bytes
    # first would make the refusal depend on the store having them.
    seen: dict[str, str] = {}
    for row in rows:
        name = row['logical_name']
        if name in seen:
            raise PlanRefused(
                f'this stage produced two artifact versions under the logical name {name!r} '
                f'({seen[name]} and {row["version_id"]}); which one the gates judged would depend on '
                f'iteration order, so the plan is refused')
        seen[name] = str(row['version_id'])
    return {row['logical_name']: {**row, 'content': store.get(row['storage_ref']).encode('utf-8')}
            for row in rows}


def _upstream_artifacts(conn: psycopg.Connection, store: ArtifactStore, stage: dict[str, Any],
                        ord_value: int) -> dict[str, dict[str, Any]]:
    if ord_value <= 1:
        return {}
    _upstream_stages(conn, stage, ord_value)  # raises unless every upstream stage is approved
    rows = artifacts.latest_project_versions(conn, stage['project_id'], stage_ord_max=ord_value)
    found: dict[str, dict[str, Any]] = {}
    for row in rows:
        if row['project_id'] != stage['project_id']:
            raise PlanRefused(f'artifact {row["logical_name"]!r} belongs to another project')
        name = row['logical_name']
        if name in found:
            raise PlanRefused(
                f'upstream stages produced two artifacts under the logical name {name!r} '
                f'({found[name]["id"]} and {row["id"]}); the plan is refused rather than picking one')
        found[name] = {**row, 'content': store.get(row['storage_ref']).encode('utf-8')}
    return found


def plan_for_attempt(conn: psycopg.Connection, store: ArtifactStore, stage: dict[str, Any], *,
                     tool_version: str, override: PlantOverride | None = None) -> live_gates.GatePlan:
    """The live plan for one stage attempt, with the plant, if any, named rather than hidden."""
    ord_value = _stage_ord(conn, stage)
    upstream = _upstream_artifacts(conn, store, stage, ord_value)
    own = _own_artifacts(conn, store, stage)
    shadowed = sorted(set(upstream) & set(own))
    if shadowed:
        raise PlanRefused(
            f'{", ".join(shadowed)}: this stage\'s own artifact may not shadow upstream artifacts under '
            f'the same logical name, because the gates would judge one and the record would name the other')
    read = {**upstream, **own}
    if not read:
        raise PlanRefused(f'stage {stage["stage_key"]!r} has produced no artifact, so there is nothing for '
                          f'its gates to judge')

    # Two artifacts can carry different logical names and still be judged as one file: a stage artifact
    # declared as `prd.json` shadows an upstream `requirements/prd.json`, because both are read as
    # `/work/prd.json`. Where a gate reads that path the assembly refuses, because the gates would judge
    # one and the record would name the other. Where no gate reads it - every stage writes its own
    # `agent_output.json`, and no gate opens one - the stage's own artifact is the one presented, and the
    # record keeps both.
    read_paths = _gate_read_paths(stage['stage_key'])
    by_work: dict[str, str] = {}
    for name in sorted(read):
        path = work_path(name)
        prior = by_work.get(path)
        if prior is not None and prior != name and _is_read_by_a_gate(path, read_paths):
            raise PlanRefused(
                f'artifacts {prior!r} and {name!r} would both be judged as {path!r}: one of them shadows '
                f'upstream artifacts under the same name, so the gates would judge one and the record '
                f'would name the other')
        if prior is None or name in own:
            by_work[path] = name

    files = {path: read[name]['content'] for path, name in by_work.items()}
    try:
        plan = stage_gates.plan_for_stage(stage['stage_key'], files, tool_version=tool_version)
    except ValueError as exc:
        # A declared input that nothing produced is a refusal, not a crash: on G1-11 it is the missing
        # critic report, and a run that dies here would be indistinguishable from a bug in the plan.
        raise PlanRefused(f'{stage["stage_key"]}: the plan cannot be built: {exc}') from exc

    sources: dict[str, tuple[str, str]] = {
        name: (str(entry.get('version_id') or entry.get('id')), str(entry['content_hash']))
        for name, entry in read.items()}
    overrides: tuple[tuple[str, str, str, str], ...] = ()
    if override is not None:
        known = dict(plan.files)
        if override.path not in known:
            raise PlanRefused(f'the plant names {override.path!r}, which is not an input of this plan '
                              f'({", ".join(sorted(known))})')
        logical = by_work.get(override.path, override.path)
        if logical in sources:
            production_version, production_hash = sources[logical]
        else:
            # The plan supplies this file from the repository rather than from an artifact, so there is no
            # production version to name. The record says so and pins the bytes that would have been used.
            production_version = 'repo'
            production_hash = hashlib.sha256(known[override.path]).hexdigest()
        overrides = ((logical, production_version, production_hash, override.reason),)
        # The plant's own hash, because `sources` names the bytes the gates actually judged.
        sources[logical] = (f'plant:{hashlib.sha256(override.content).hexdigest()}',
                            hashlib.sha256(override.content).hexdigest())
        known[override.path] = override.content
        plan = replace(plan, files=tuple(sorted(known.items())))

    return replace(plan, plant=None if override is None else override.describe(),
                   sources=tuple(sorted((name, version, digest)
                                        for name, (version, digest) in sources.items())),
                   overrides=overrides)
