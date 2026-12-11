"""An independent reader for the plan's 4.2 bundle format.

Deliberately does not import ``pipe.bundles``: if the writer and this parser shared
code, a golden comparison would prove nothing about conformance.
"""
from __future__ import annotations

SECTIONS = [
    "1. HEADER",
    "2. GATE SUMMARY TABLE",
    "3. WAIVERS IN EFFECT",
    "4. RAW GATE OUTPUT",
    "5. CHECKLIST",
    "6. PRIOR ROUND",
    "7. ARTIFACTS, upstream first",
    "8. ASKS",
    "9. PROVIDER EVIDENCE",
    "10. RECONCILIATION",
]

HEADER_KEYS = [
    "project_id:", "project_name:", "data_class:", "stage:", "outer_round:",
    "bundle_hash:", "pack_pair:", "pipeline_version:", "inner_repairs_used:",
    "rounds_so_far:", "source_commit:", "source_tree:", "working_tree:", "attempts:",
]

GATE_TABLE_COLUMNS = ["gate_id", "blocking", "status", "duration_ms", "gate_def_version"]


class ConformanceError(AssertionError):
    pass


def parse(text: str) -> dict[str, list[str]]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "=== REVIEW BUNDLE ===":
        raise ConformanceError("bundle does not start with the REVIEW BUNDLE banner")
    found = [line.strip() for line in lines if line.strip() in SECTIONS]
    if found != SECTIONS:
        raise ConformanceError(f"sections out of order or missing: found {found}")

    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in lines[1:]:
        stripped = line.strip()
        if stripped in SECTIONS:
            current = stripped
            sections[current] = []
            continue
        if current is not None:
            sections[current].append(line)

    header = "\n".join(sections["1. HEADER"])
    missing = [key for key in HEADER_KEYS if key not in header]
    if missing:
        raise ConformanceError(f"header is missing {missing}")

    table = sections["2. GATE SUMMARY TABLE"]
    if not table:
        raise ConformanceError("gate summary table is empty")
    columns = [part.strip() for part in table[0].split("|")]
    for column in GATE_TABLE_COLUMNS:
        if column not in columns:
            raise ConformanceError(f"gate summary table has no {column} column: {columns}")

    for name in SECTIONS:
        if not sections[name]:
            raise ConformanceError(f"section {name} has no body")
    return sections
