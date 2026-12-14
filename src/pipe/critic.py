"""The critic pass: a stage's structured report, recorded as an artifact of a critic attempt.

G1-11 reads this report, and the definition rules that the report is a first-class stage artifact authored
by the critic role rather than a file the author wrote. It carries the critic's model id and its own hash,
so a gate result names the report it judged, and the row can be re-read unchanged when a real provider runs.

The pass runs before the stage's gates, because a gate over a report has to have the report. Under M4 the
critic is the stub, so what this proves is the shape and the provenance, not that a model finds a
contradiction.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any


def canonical(report: dict[str, Any]) -> bytes:
    """The report's canonical bytes with the hash field removed: a file cannot contain its own hash."""
    body = {key: value for key, value in report.items() if key != 'report_sha256'}
    return json.dumps(body, sort_keys=True, separators=(',', ':')).encode('utf-8')


def build(payload: dict[str, Any], *, model_id: str) -> str:
    """The report text: the critic's output shape, its model id, and its own hash."""
    report = {**payload, 'model_id': model_id}
    report['report_sha256'] = hashlib.sha256(canonical(report)).hexdigest()
    return json.dumps(report, indent=2, sort_keys=True) + '\n'
