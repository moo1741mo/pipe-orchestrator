"""Prompt builder: every prompt is rebuilt from stored artifacts (plan section 2.1).

Prompts never come from a provider conversation, so the router can fail over
without losing context, and the same inputs always produce the same prompt hash.
Skeletons are the ones in Appendix A, filled at run time from the registry and the
stored artifacts.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import psycopg

from . import artifacts, budget, context, db, protected
from .adapters.base import Request
from .hashing import sha256_text
from .store import ArtifactStore

AUTHOR_ROLE = """ROLE
You are the {stage} author for a {frontend_pack} + {backend_pack} project.
Your output is checked by automated gates and by an adversarial reviewer.
Passing gates is necessary, not sufficient.

TASK
{task}

INPUTS (authoritative; do not contradict them)
{inputs}

CONSTRAINTS
- Use only the libraries and patterns already in the skeleton. Do not add dependencies.
  If you believe one is needed, write it under ASKS and do not use it.
- Do not edit protected paths: {protected_paths}.
- Follow the contract exactly. If it looks wrong, write it under CONTRACT_ISSUES
  and do not work around it.
- If a requirement is ambiguous or missing, write it under ASSUMPTIONS or ASKS.
  Never invent behavior silently.
- Never write a test that cannot fail. Every test asserts a specific outcome
  from a stated acceptance criterion.
- Do not write code that calls a function, flag or package you are not certain exists.
  Use only APIs visible in the skeleton or the installed lockfile.

KNOWN MISTAKES (check your work against each one)
{known_mistakes}

CHECKLIST (fill every item)
{checklist}
For each item give: status (done | not_applicable | not_done), and evidence
(file:line, test name or rule id). not_applicable and not_done need a reason.
Never leave an item blank.

OUTPUT (JSON only, matching the schema)
{{ files: [{{path, content}}],
  checklist: [{{id, status, evidence, reason}}],
  assumptions: [], asks: [], contract_issues: [] }}
"""

CRITIC_ROLE = """ROLE
You are an adversarial reviewer. Your job is to find defects, not to summarize
or praise. You did not write this. Assume it is wrong until evidence shows otherwise.

INPUTS
{inputs}

PROCEDURE
1. For every checklist item, verify the evidence exists and supports the claim.
   Evidence you cannot verify is a defect.
2. For every item in KNOWN MISTAKES, search the artifacts for that specific mistake.
3. Look for what is absent: missing authorization checks, missing states, missing
   tests for failure paths, missing error handling, missing indexes.
4. Check consistency across artifacts: requirements, design, contract, schema, code, tests.
5. Do not report style preferences. Do not repeat gate findings unless gate output is wrong.

KNOWN MISTAKES
{known_mistakes}

OUTPUT (JSON only)
{{ defects: [{{id, severity: blocker|major|minor, location, defect,
             why_it_matters, required_fix, verification}}],
  unverifiable_items: [],
  gate_gap_suggestions: [] }}
If you find no defects, return an empty list plus one line naming the checks you ran.
"""

REPAIR_ROLE = """ROLE
You are repairing a rejected submission. Fix only what is listed.

BRIEF
{brief}

OUTPUT (JSON only)
{{ files: [{{path, content}}],
  change_log: [{{id, status: fixed|cannot_fix|disagree, change, verification, reason}}] }}
"""


# The answer shape AUTHOR_ROLE and REPAIR_ROLE already state in words. Until step 10 no request
# carried it, because a stub answered with a fixture; a provider has to be told the shape it must
# answer in, and the strict schemas below are that shape and nothing more. Both are taken from the
# OUTPUT blocks of the two roles above, field for field, so the prompt and the schema cannot drift
# apart without this file changing.
AUTHOR_OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "files": {"type": "array", "items": {
            "type": "object",
            "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
            "required": ["path", "content"], "additionalProperties": False}},
        "checklist": {"type": "array", "items": {
            "type": "object",
            "properties": {"id": {"type": "string"},
                           "status": {"type": "string", "enum": ["done", "not_applicable", "not_done"]},
                           "evidence": {"type": "string"}, "reason": {"type": "string"}},
            "required": ["id", "status", "evidence", "reason"], "additionalProperties": False}},
        "assumptions": {"type": "array", "items": {"type": "string"}},
        "asks": {"type": "array", "items": {"type": "string"}},
        "contract_issues": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["files", "checklist", "assumptions", "asks", "contract_issues"],
    "additionalProperties": False,
}

REPAIR_OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "files": {"type": "array", "items": {
            "type": "object",
            "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
            "required": ["path", "content"], "additionalProperties": False}},
        "change_log": {"type": "array", "items": {
            "type": "object",
            "properties": {"id": {"type": "string"},
                           "status": {"type": "string",
                                      "enum": ["fixed", "cannot_fix", "disagree"]},
                           "change": {"type": "string"}, "verification": {"type": "string"},
                           "reason": {"type": "string"}},
            "required": ["id", "status", "change", "verification", "reason"],
            "additionalProperties": False}},
    },
    "required": ["files", "change_log"],
    "additionalProperties": False,
}

# The one string this step adds. Everything the author is told is in the rendered prompt, which
# travels whole as the request's context; this line only tells the provider where its answer goes,
# which is what the prompt's own "OUTPUT (JSON only, matching the schema)" line refers to.
AUTHOR_SYSTEM = ("You are a stage author in a staged pipeline. Answer only with the JSON object "
                 "the response schema describes, and put nothing outside it.")


def author_request(*, prompt_text: str, model_id: str, stage_key: str,
                   max_output_tokens: int, repair: bool = False,
                   reasoning_effort: str | None = None,
                   headroom: int | None = None) -> Request:
    """The request a provider is asked to answer: the rendered prompt, and the shape to answer in.

    ``prompt_text`` is the prompt this module built, unchanged and complete. The schema is the
    OUTPUT block of the role that produced it. Nothing here decides whether the call may be made:
    that is the execution path's decision, and this function is only reached once it has been made.
    """
    return Request(
        model_id=model_id,
        system_prompt=AUTHOR_SYSTEM,
        context=prompt_text,
        response_schema=REPAIR_OUTPUT_SCHEMA if repair else AUTHOR_OUTPUT_SCHEMA,
        # R9-2: a reasoning model spends its thinking out of this same budget, so the caller's
        # wanted answer size is not the number to ask the provider for.
        max_output_tokens=budget.output_budget(model_id, max_output_tokens, headroom=headroom),
        reasoning_effort=reasoning_effort,
        schema_name=f"{stage_key}_{'repair' if repair else 'author'}",
    )


def _packs(conn: psycopg.Connection, project: dict[str, Any]) -> tuple[str, str]:
    frontend = db.q1(conn, "SELECT id FROM pack WHERE id = %s", (project["frontend_pack_id"],))
    backend = db.q1(conn, "SELECT id FROM pack WHERE id = %s", (project["backend_pack_id"],))
    return (frontend["id"] if frontend else "?", backend["id"] if backend else "?")


def _task_text(stage: dict[str, Any], brief: dict[str, Any] | None) -> str:
    task = f"{stage['title']} (stage {stage['ord']} of 9, tier {stage['tier']})"
    if brief is None:
        return task
    return (f"{task}\n\nINPUT BRIEF ({brief['name']} v{brief['version_no']}, "
            f"sha256 {brief['content_hash']}). Build to this brief:\n{brief['text'].rstrip()}")


def _render_inputs(store: ArtifactStore, versions: Iterable[dict[str, Any]]) -> str:
    blocks: list[str] = []
    for version in versions:
        blocks.append(f"[P1 {version['logical_name']} v{version['version_no']}]")
        blocks.append(store.get(version["storage_ref"]).rstrip("\n"))
    return "\n".join(blocks) if blocks else "(none: first stage)"


def build_author_prompt(
    conn: psycopg.Connection,
    store: ArtifactStore,
    *,
    project: dict[str, Any],
    stage: dict[str, Any],
    catalog: dict[str, Any],
    upstream_versions: list[dict[str, Any]],
    brief: dict[str, Any] | None = None,
) -> str:
    frontend, backend = _packs(conn, project)
    checklist = "\n".join(
        f"- {item['id']} {item['text']}" for item in catalog["checklists"].get(stage["stage_key"], [])
    )
    return AUTHOR_ROLE.format(
        stage=stage["stage_key"],
        frontend_pack=frontend,
        backend_pack=backend,
        task=_task_text(stage, brief),
        inputs=_render_inputs(store, upstream_versions),
        protected_paths=", ".join(protected.protected_paths_for(conn, project)),
        known_mistakes=catalog["known_mistakes"].get(stage["stage_key"], ""),
        checklist=checklist or "(no checklist for this stage)",
    )


def packed_author_prompt(
    conn: psycopg.Connection,
    store: ArtifactStore,
    *,
    project: dict[str, Any],
    stage: dict[str, Any],
    catalog: dict[str, Any],
    upstream_versions: list[dict[str, Any]],
    budget: int,
    summarise: Any = None,
    brief: dict[str, Any] | None = None,
) -> tuple[str, context.Pack]:
    """The author prompt built through the reduction ladder, with its pack and its record.

    The role, the task and the constraints are P0: they are never dropped, truncated or
    summarised. The project packs are P1 and share that protection. What gives way, in the ladder's
    order, is the catalog material (P3) and then the upstream inputs (P2), so a reduced prompt is a
    smaller context and not a different instruction.
    """
    frontend, backend = _packs(conn, project)
    checklist = "\n".join(
        f"- {item['id']} {item['text']}" for item in catalog["checklists"].get(stage["stage_key"], [])
    )
    items = [
        context.Item("p1-packs", "P1", f"{frontend}\n{backend}"),
        context.Item("p2-inputs", "P2", _render_inputs(store, upstream_versions)),
        context.Item("p3-mistakes", "P3", catalog["known_mistakes"].get(stage["stage_key"], "") or ""),
        context.Item("p3-checklist", "P3", checklist or "(no checklist for this stage)"),
    ]
    packed = context.pack(items, budget=budget, summarise=summarise)
    kept = {item.key: item.text for item in packed.items}
    text = (AUTHOR_ROLE.format(
            stage=stage["stage_key"],
            frontend_pack=frontend,
            backend_pack=backend,
            task=_task_text(stage, brief),
            inputs=kept.get("p2-inputs", "(omitted: the context was reduced to fit)"),
            protected_paths=", ".join(protected.protected_paths_for(conn, project)),
            known_mistakes=kept.get("p3-mistakes", "(omitted: the context was reduced to fit)"),
            checklist=kept.get("p3-checklist", "(omitted: the context was reduced to fit)"),
        ))
    # The hash that identifies the pack is taken over the bytes that are actually sent to the
    # adapter, not over the item list: two different serialised inputs must not share a hash.
    record = dict(packed.record, pack_hash=sha256_text(text), input_sha256=sha256_text(text))
    return text, context.Pack(items=packed.items, record=record)


def build_critic_prompt(
    conn: psycopg.Connection,
    store: ArtifactStore,
    *,
    project: dict[str, Any],
    stage: dict[str, Any],
    catalog: dict[str, Any],
    versions: list[dict[str, Any]],
    gate_lines: list[str],
) -> str:
    inputs = _render_inputs(store, versions)
    gate_block = "\n".join(gate_lines) if gate_lines else "(no gate results)"
    return CRITIC_ROLE.format(
        inputs=f"{inputs}\n\nGATE OUTPUT\n{gate_block}",
        known_mistakes=catalog["known_mistakes"].get(stage["stage_key"], ""),
    )


def build_repair_prompt(*, brief: str, input_brief: dict[str, Any] | None = None) -> str:
    """The repair prompt. A stage that was authored against an input brief is repaired against the
    same revision of it, so the repair cannot drift to words the author never saw."""
    text = REPAIR_ROLE.format(brief=brief.rstrip("\n"))
    if input_brief is None:
        return text
    return text.replace("\nOUTPUT (JSON only)", (
        f"\nINPUT BRIEF the submission was authored against ({input_brief['name']} "
        f"v{input_brief['version_no']}, sha256 {input_brief['content_hash']}):\n"
        f"{input_brief['text'].rstrip()}\n\nOUTPUT (JSON only)"), 1)


def upstream_versions(conn: psycopg.Connection, project: dict[str, Any],
                      stage: dict[str, Any]) -> list[dict[str, Any]]:
    """Latest versions of every artifact produced by a strictly earlier stage."""
    return artifacts.latest_project_versions(conn, project["id"], stage_ord_max=stage["ord"])
