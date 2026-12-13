#!/usr/bin/env python3
"""Extract the stage, gate, checklist and known-mistake catalog from the plan text.

The plan (docs/reference/pipeline-build-plan.txt) is the source of truth for gate
IDs, gate rules, stage order and the per-stage checklists. This script turns it
into fixtures/catalog.json so the orchestrator seeds from the document instead of
from a hand-typed copy. Re-run it if the plan changes:

    python3 scripts/extract_catalog.py

Parsing notes: the plan was written in a table-to-text converter that hard-wraps
long cells mid-word and separates cells with a blank + tab + blank line. The
parser below works on blocks, not lines.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLAN = ROOT / "docs" / "reference" / "pipeline-build-plan.txt"
OUT = ROOT / "fixtures" / "catalog.json"

STAGES = [
    # key, ord, author tier, gate set, needs_approval, approval_role, title
    ("requirements", 1, "T1", "G1", True, "client", "Intake, feasibility pass, scoped requirements"),
    ("design", 2, "T2", "G2", True, "client", "Interactive HTML mockups from design system"),
    ("contract_schema", 3, "T1", "G3", True, "human_reviewer",
     "Architecture, OpenAPI, SQL schema, authz matrix, threat model"),
    ("backend", 4, "T2", "G4", False, None, "Backend build in the chosen pack"),
    ("frontend", 5, "T2", "G5", False, None, "Frontend build in the chosen pack"),
    ("integration", 6, "T2", "G6", False, None, "Both composed, e2e on acceptance criteria"),
    ("qa_security", 7, "T3", "G7", True, "human_reviewer", "Full scans, ASVS evidence, traceability"),
    ("staging_acceptance", 8, "T3", "G8", True, "client", "Staging deploy, client acceptance"),
    ("handoff", 9, "T3", "G9", True, "owner", "README, runbook, source transfer"),
]

GATE_SET_STAGE = {f"G{i}": s[0] for i, s in enumerate(STAGES, start=1)}
VALID_BLOCKING = {"Yes", "No", "Yes (blockers)"}


def _blocks(lines: list[str]) -> list[str]:
    """Split a region into cells: text blocks separated by blank/tab-only lines."""
    blocks: list[str] = []
    cur: list[str] = []
    for line in lines:
        if line.strip() == "" or line.strip() == "\t":
            if cur:
                blocks.append("\n".join(cur))
                cur = []
        else:
            cur.append(line.rstrip())
    if cur:
        blocks.append("\n".join(cur))
    return blocks


def join_wrapped(lines: list[str]) -> str:
    """Join hard-wrapped lines, closing a word the converter split (D-36).

    The plan was produced by a table-to-text converter that wraps long cells at a fixed
    width, sometimes in the middle of a word: ``application/probl`` then ``em+json``,
    ``sta`` then ``ging``, ``break`` then ``s uniqueness``. Joining every line with a
    space leaves those splits in the text, and the text is what the agents are prompted
    with. A wrap that lands inside a word is closed here; a line that starts with
    whitespace was a real word break and keeps its space.
    """
    out = ""
    for raw in lines:
        part = raw.strip()
        if not part:
            continue
        if not out:
            out = part
        elif out[-1:].isalnum() and part[:1].islower() and raw[:1] not in (" ", "\t"):
            out += part  # the converter wrapped inside a word
        else:
            out += " " + part
    return re.sub(r"\s+", " ", out).strip()


def _join_rule(parts: list[str]) -> str:
    lines: list[str] = []
    for part in parts:
        lines.extend(part.split("\n"))
    return join_wrapped(lines)


def extract_gates(lines: list[str]) -> list[dict]:
    start = next(i for i, line in enumerate(lines) if line.startswith("Appendix B."))
    end = next(i for i, line in enumerate(lines) if line.startswith("Appendix C."))
    ids = [(i, lines[i].strip()) for i in range(start, end) if re.fullmatch(r"G[1-9]-\d\d", lines[i].strip())]
    gates: list[dict] = []
    seen: set[str] = set()
    for pos, (i, gid) in enumerate(ids):
        if gid in seen:
            continue
        stop = ids[pos + 1][0] if pos + 1 < len(ids) else end
        blocks = _blocks(lines[i + 1 : stop])
        if not blocks:
            continue
        name = blocks[0].replace("\n", " ").strip()
        rule_parts: list[str] = []
        blocking = ""
        for block in blocks[1:]:
            text = block.replace("\n", " ").strip()
            if text in VALID_BLOCKING:
                blocking = text
                break
            rule_parts.append(block)
        if not blocking:
            continue
        seen.add(gid)
        gates.append(
            {
                "id": gid,
                "stage_key": GATE_SET_STAGE[gid.split("-")[0]],
                "name": name,
                "rule": _join_rule(rule_parts),
                "blocking": blocking != "No",
                "blocking_raw": blocking,
                "version": 1,
            }
        )
    return gates


def extract_checklists(lines: list[str]) -> dict[str, list[dict]]:
    start = next(i for i, line in enumerate(lines) if line.startswith("Appendix C."))
    end = next(i for i, line in enumerate(lines) if line.startswith("Appendix D."))
    out: dict[str, list[dict]] = {}
    stage_by_index = {str(i): s[0] for i, s in enumerate(STAGES, start=1)}
    region = lines[start:end]
    index = 0
    while index < len(region):
        m = re.match(r"^(C[1-9])-(\d\d) (.+)$", region[index].strip())
        if not m:
            index += 1
            continue
        # A wrapped item continues on the lines that follow it, up to the next item or
        # stage heading (D-36: C3-03 and C5-10 were truncated at the wrap). The walk uses
        # the region's own index: the earlier version offset from ``start`` and then again
        # from the line's first occurrence in the whole file, which cut those two items
        # short and would have cut any item whose text repeated.
        parts = [m.group(3)]
        index += 1
        while index < len(region):
            text = region[index].strip()
            if not text or re.match(r"^C[1-9](-\d\d)?[ .]", text):
                break
            parts.append(region[index])
            index += 1
        stage_key = stage_by_index[m.group(1)[1:]]
        out.setdefault(stage_key, []).append(
            {"id": f"{m.group(1)}-{m.group(2)}", "text": join_wrapped(parts)})
    return out


def extract_known_mistakes(lines: list[str]) -> dict[str, str]:
    start = next(i for i, line in enumerate(lines) if line.startswith("Appendix D."))
    end = next(i for i, line in enumerate(lines) if line.startswith("Appendix E."))
    region = lines[start:end]
    heads = [(i, line.strip()) for i, line in enumerate(region) if re.match(r"^D[1-9]", line.strip())]
    out: dict[str, str] = {}
    for pos, (i, head) in enumerate(heads):
        stop = heads[pos + 1][0] if pos + 1 < len(heads) else len(region)
        # The same wrap rule as the checklists: this cell wrapped inside "break s
        # uniqueness", and joining with a space left the split in the text (D-36).
        body = join_wrapped(region[i + 1 : stop])
        label = head.split(".")[0]  # "D1", "D8 and D9"
        indexes = [int(d) for d in re.findall(r"\d", label)]
        for idx in indexes:
            out[STAGES[idx - 1][0]] = body
    return out


def refuse_downgrades(path: Path, extracted: list[dict]) -> None:
    """Never overwrite a gate with a lower version than the catalogue already carries.

    The extractor reads Appendix B, which knows nothing about a decision made after it was written.
    Writing version 1 over a gate the repository has since implemented would silently restore the
    placeholder, and because the seed reads the same file the suite would stay green on a gate that
    no longer has a producer. So the existing catalogue is authoritative for anything this extractor
    would downgrade: it refuses, names the gate and both versions, and leaves the file untouched.
    """
    if not path.exists():
        return
    existing = {gate["id"]: gate for gate in json.loads(path.read_text(encoding="utf-8"))["gates"]}
    downgrades = []
    for gate in extracted:
        gate_id = gate["id"]
        if gate_id in existing and existing[gate_id].get("version", 1) > gate.get("version", 1):
            downgrades.append((gate_id, existing[gate_id].get("version", 1), gate.get("version", 1)))
    if downgrades:
        detail = ", ".join(f"{gate_id} (catalogue v{have} > extracted v{got})"
                           for gate_id, have, got in sorted(downgrades))
        raise SystemExit(f"refusing to write {path}: the extraction would downgrade {detail}. "
                         f"A gate whose definition moved on is not the extractor's to revert; "
                         f"change it with a new version and a reason, or remove it from the "
                         f"catalogue deliberately.")


def main() -> None:
    lines = PLAN.read_text().split("\n")
    catalog = {
        "plan_version": "Pipeline Build Plan (delivered 2026-12-05)",
        "stages": [
            {
                "key": key,
                "ord": ord_,
                "tier": tier,
                "gate_set": gate_set,
                "needs_approval": needs,
                "approval_role": role,
                "title": title,
                "max_inner_repairs": 3,
                "max_outer_rounds": 3,
            }
            for key, ord_, tier, gate_set, needs, role, title in STAGES
        ],
        "gates": extract_gates(lines),
        "checklists": extract_checklists(lines),
        "known_mistakes": extract_known_mistakes(lines),
    }
    refuse_downgrades(OUT, catalog["gates"])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(catalog, indent=2, ensure_ascii=False) + "\n")
    print(f"wrote {OUT} gates={len(catalog['gates'])} "
          f"checklists={sum(len(v) for v in catalog['checklists'].values())} "
          f"stages={len(catalog['stages'])}")


if __name__ == "__main__":
    main()
