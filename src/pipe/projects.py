"""Projects, their stage rows and the run preconditions.

Release 1 is operator-driven: a person creates a project, runs each stage, records
the review and records the approval (plan section 2.5).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import psycopg

from . import PIPELINE_VERSION, db, events, policy, registry
from .ids import stable_id


class ProjectError(RuntimeError):
    pass


def create_project(
    conn: psycopg.Connection,
    *,
    name: str,
    data_class: str,
    frontend_pack_id: str,
    backend_pack_id: str,
    pipeline_version: str = PIPELINE_VERSION,
    actor: str = "operator",
    stages: list[str] | None = None,
) -> dict[str, Any]:
    """Create a project and its stage rows.

    ``stages`` limits the rows to the named stage keys, in pipeline order. The M1 gate
    project uses it to hold only its own stage: a gate stage has no client pipeline
    around it, so it must not inherit one.
    """
    for pack_id, expected_kind in ((frontend_pack_id, "frontend"), (backend_pack_id, "backend")):
        pack = registry.pack(conn, pack_id)
        if pack is None:
            raise ProjectError(f"unknown pack {pack_id!r}")
        if pack["kind"] != expected_kind:
            raise ProjectError(f"pack {pack_id!r} is a {pack['kind']} pack, expected {expected_kind}")
        if pack["status"] != "available":
            raise ProjectError(f"pack {pack_id!r} is {pack['status']}, not available")
    if not registry.pair_certified(conn, frontend_pack_id, backend_pack_id):
        raise ProjectError(f"pair {frontend_pack_id} + {backend_pack_id} is not certified")

    project_id = stable_id("project", name)
    db.x(
        conn,
        """
        INSERT INTO project (id, name, data_class, frontend_pack_id, backend_pack_id,
                             mobile_pack_id, pipeline_version)
        VALUES (%s, %s, %s, %s, %s, NULL, %s)
        """,
        (project_id, name, data_class, frontend_pack_id, backend_pack_id, pipeline_version),
    )
    stage_rows = registry.stage_defs(conn)
    if stages is not None:
        wanted = list(stages)
        stage_rows = [stage for stage in stage_rows if stage["key"] in wanted]
        stage_rows.sort(key=lambda stage: wanted.index(stage["key"]))
    for index, stage in enumerate(stage_rows):
        db.x(
            conn,
            """
            INSERT INTO stage (id, project_id, stage_key, state, outer_round, inner_repairs_used, escalation_level)
            VALUES (%s, %s, %s, %s, 1, 0, 0)
            """,
            (stable_id("stage", project_id, stage["key"]), project_id, stage["key"],
             "ready" if index == 0 else "pending"),
        )
    events.log_event(conn, actor, "project.created",
                     {"name": name, "data_class": data_class,
                      "frontend_pack_id": frontend_pack_id, "backend_pack_id": backend_pack_id},
                     project_id=project_id)
    project = get_project(conn, name)
    assert project is not None
    return project


BRIEF_NAMES = ("intake", "design")
BRIEF_FOR_STAGE = {"requirements": "intake", "design": "design"}


def register_brief(conn: psycopg.Connection, store: Any, project_id: str, name: str, text: str,
                   *, actor: str = "operator") -> dict[str, Any]:
    """Record a new version of a project's brief. Earlier versions stay; nothing is overwritten."""
    if name not in BRIEF_NAMES:
        raise ProjectError(f"unknown brief {name!r}; the briefs are {', '.join(BRIEF_NAMES)}")
    if not text.strip():
        raise ProjectError(f"the {name} brief is empty")
    last = db.q1(conn, "SELECT max(version_no) AS n FROM project_brief WHERE project_id = %s AND name = %s",
                 (project_id, name))
    version_no = ((last or {}).get("n") or 0) + 1
    digest, ref = store.put(text)
    db.x(conn,
         """INSERT INTO project_brief (id, project_id, name, version_no, content_hash, storage_ref, created_by)
            VALUES (%s, %s, %s, %s, %s, %s, %s)""",
         (stable_id("project_brief", project_id, name, version_no), project_id, name, version_no,
          digest, ref, actor))
    events.log_event(conn, actor, "project.brief_registered",
                     {"name": name, "version_no": version_no, "content_hash": digest},
                     project_id=project_id)
    row = db.q1(conn, "SELECT * FROM project_brief WHERE project_id = %s AND name = %s AND version_no = %s",
                (project_id, name, version_no))
    assert row is not None
    return row


def input_hash(upstream: list[dict[str, Any]], brief: dict[str, Any] | None = None) -> str:
    """The hash an attempt records for everything it was built from: upstream versions and the brief."""
    from .hashing import canonical_hash

    rows: list[list[Any]] = [[v["logical_name"], v["version_no"], v["content_hash"]] for v in upstream]
    if brief is not None:
        rows.append([f"brief/{brief['name']}", brief["version_no"], brief["content_hash"]])
    return canonical_hash(rows)


def brief_used(conn: psycopg.Connection, store: Any, project: dict[str, Any], stage: dict[str, Any],
               upstream: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The brief revision the stage's latest author attempt was made against.

    Recovered from the attempt's own recorded input hash, so nothing is trusted that the attempt
    did not record. None when the stage takes no brief or no registered revision reproduces the
    hash, which a caller must treat as "unknown", never as "the newest".
    """
    name = BRIEF_FOR_STAGE.get(stage["stage_key"])
    if name is None:
        return None
    author = db.q1(conn, """SELECT input_bundle_hash FROM attempt
                             WHERE stage_id = %s AND kind = 'author'
                             ORDER BY started_at DESC LIMIT 1""", (stage["id"],))
    if author is None:
        return None
    for row in db.q(conn, "SELECT version_no FROM project_brief WHERE project_id = %s AND name = %s "
                          "ORDER BY version_no DESC", (project["id"], name)):
        version = brief_version(conn, store, project["id"], name, row["version_no"])
        if input_hash(upstream, version) == author["input_bundle_hash"]:
            return version
    return None


def brief_version(conn: psycopg.Connection, store: Any, project_id: str, name: str,
                  version_no: int) -> dict[str, Any]:
    row = db.q1(conn, "SELECT * FROM project_brief WHERE project_id = %s AND name = %s AND version_no = %s",
                (project_id, name, version_no))
    if row is None:
        raise ProjectError(f"no {name} brief v{version_no}")
    return dict(row, text=store.get(row["storage_ref"]))


def latest_brief(conn: psycopg.Connection, store: Any, project_id: str, name: str) -> dict[str, Any] | None:
    row = db.q1(conn, """SELECT * FROM project_brief WHERE project_id = %s AND name = %s
                          ORDER BY version_no DESC LIMIT 1""", (project_id, name))
    if row is None:
        return None
    return dict(row, text=store.get(row["storage_ref"]))


def get_project(conn: psycopg.Connection, ref: str) -> dict[str, Any] | None:
    return db.q1(conn, "SELECT * FROM project WHERE name = %s OR id::text = %s", (ref, ref))


def require_project(conn: psycopg.Connection, ref: str) -> dict[str, Any]:
    project = get_project(conn, ref)
    if project is None:
        raise ProjectError(f"no project {ref!r}")
    return project


def stages(conn: psycopg.Connection, project_id: str) -> list[dict[str, Any]]:
    return db.q(
        conn,
        """
        SELECT s.*, d.ord, d.tier, d.gate_set, d.needs_approval, d.approval_role,
               d.max_inner_repairs, d.max_outer_rounds, d.title
          FROM stage s JOIN stage_def d ON d.key = s.stage_key
         WHERE s.project_id = %s ORDER BY d.ord
        """,
        (project_id,),
    )


def stage_row(conn: psycopg.Connection, project_id: str, stage_key: str) -> dict[str, Any]:
    row = db.q1(
        conn,
        """
        SELECT s.*, d.ord, d.tier, d.gate_set, d.needs_approval, d.approval_role,
               d.max_inner_repairs, d.max_outer_rounds, d.title
          FROM stage s JOIN stage_def d ON d.key = s.stage_key
         WHERE s.project_id = %s AND s.stage_key = %s
        """,
        (project_id, stage_key),
    )
    if row is None:
        raise ProjectError(f"project {project_id} has no stage {stage_key!r}")
    return row


class ProviderAvailability:
    """The typed answer to "may any configured provider serve this project's data class".

    The distinction is the point. A registry with active, enabled providers but none allowed to
    receive this project's data class is a recoverable capacity condition; a registry with no
    active enabled provider at all is a configuration refusal. Activation is deliberately not
    consulted here: a provider that is not activated is an authorization problem and must never
    be reported as capacity.
    """

    ELIGIBLE = "eligible"
    NO_PROVIDER_FOR_DATA_CLASS = "no_provider_for_data_class"
    NO_PROVIDER_CONFIGURED = "no_provider_configured"


@dataclass(frozen=True)
class Availability:
    """One classification, with the provider ids it was made from."""

    outcome: str
    data_class: str
    candidates: tuple[str, ...]
    eligible: tuple[str, ...]

    @property
    def is_capacity(self) -> bool:
        """True only for the recoverable case: providers exist, none may see this data."""
        return self.outcome == ProviderAvailability.NO_PROVIDER_FOR_DATA_CLASS

    def as_dict(self) -> dict[str, Any]:
        return {
            "outcome": self.outcome,
            "data_class": self.data_class,
            "candidates": list(self.candidates),
            "eligible": list(self.eligible),
        }


def availability(conn: psycopg.Connection, project: dict[str, Any]) -> Availability:
    """Classify whether any configured provider may serve this project's data class."""
    # The status column is read in policy, not here: which providers count as active is a policy
    # decision, and this module only turns that answer into a classification.
    found = policy.provider_availability(conn, project["data_class"])
    candidates = tuple(found["active"])
    eligible = tuple(found["eligible"])
    if eligible:
        outcome = ProviderAvailability.ELIGIBLE
    elif candidates:
        outcome = ProviderAvailability.NO_PROVIDER_FOR_DATA_CLASS
    else:
        outcome = ProviderAvailability.NO_PROVIDER_CONFIGURED
    return Availability(outcome=outcome, data_class=project["data_class"],
                        candidates=candidates, eligible=eligible)


def preconditions(conn: psycopg.Connection, project: dict[str, Any], stage_key: str) -> list[str]:
    """Everything plan section 2.5 requires before a stage may start.

    Predecessor stages approved, no stale input artifacts, the chosen pair is still
    certified, and the router has at least one provider allowed for this data class.
    """
    problems: list[str] = []
    current = stage_row(conn, project["id"], stage_key)
    for stage in stages(conn, project["id"]):
        if stage["ord"] < current["ord"] and stage["state"] != "approved":
            problems.append(f"predecessor {stage['stage_key']} is {stage['state']}, not approved")

    stale = db.q(
        conn,
        """
        SELECT a.logical_name, v.version_no
          FROM artifact_version v
          JOIN artifact a ON a.id = v.artifact_id
          JOIN attempt at ON at.id = v.produced_by_attempt_id
          JOIN stage s ON s.id = at.stage_id
          JOIN stage_def d ON d.key = s.stage_key
         WHERE a.project_id = %s AND v.status = 'stale' AND d.ord < %s
         ORDER BY a.logical_name
        """,
        (project["id"], current["ord"]),
    )
    for row in stale:
        problems.append(f"input artifact {row['logical_name']} v{row['version_no']} is stale")

    if not registry.pair_certified(conn, project["frontend_pack_id"], project["backend_pack_id"]):
        problems.append("the chosen pack pair is no longer certified")
    for pack_id in (project["frontend_pack_id"], project["backend_pack_id"]):
        pack = registry.pack(conn, pack_id)
        if pack is None or pack["status"] != "available":
            problems.append(f"pack {pack_id} is not available")

    # D-29: a provider that is not active is not an allowed provider. The diagnostic line stays
    # in the problem list for every caller; whether the condition is recoverable capacity or a
    # configuration refusal is a separate, typed question (see ``availability``).
    if availability(conn, project).outcome != ProviderAvailability.ELIGIBLE:
        problems.append(
            f"no active enabled provider is allowed for data class {project['data_class']}")
    return problems


def status(conn: psycopg.Connection, project: dict[str, Any]) -> dict[str, Any]:
    stage_rows = stages(conn, project["id"])
    bundles = db.q(
        conn,
        "SELECT stage_id, count(*) AS n FROM bundle GROUP BY stage_id",
    )
    bundle_counts = {row["stage_id"]: row["n"] for row in bundles}
    return {
        "project": {
            "id": project["id"],
            "name": project["name"],
            "data_class": project["data_class"],
            "frontend_pack_id": project["frontend_pack_id"],
            "backend_pack_id": project["backend_pack_id"],
            "pipeline_version": project["pipeline_version"],
        },
        "stages": [
            {
                "key": s["stage_key"],
                "ord": s["ord"],
                "state": s["state"],
                "outer_round": s["outer_round"],
                "inner_repairs_used": s["inner_repairs_used"],
                "bundles": bundle_counts.get(s["id"], 0),
            }
            for s in stage_rows
        ],
    }
