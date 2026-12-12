"""Assemble the M2-CANARY capture from the canary job's own traces.

The row is not the detector and the detector is not the tests. The harness runs the production code
under strace inside a namespace, ``pipe.canary`` classifies what the trace shows, and this script
turns the traces the job wrote into the one file the row reads: the run it came from, the commit it
ran on, and per scenario the trace hash, the number of attempts and what the classifier found.

It runs in the canary job after ``make canary``, so the capture travels with the traces it names.
Assembling it anywhere else would mean citing a run whose traces nobody kept.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from pathlib import Path
from typing import Any

CAPTURE_FILE = "capture.json"
SCENARIOS = ("scenario1", "scenario2a", "scenario2b")


def _trace_for(scenario: str, directories: list[Path]) -> Path | None:
    """The trace for one scenario, from the run directory whose name carries it."""
    for directory in directories:
        if f"canary-{scenario}" not in directory.name:
            continue
        for candidate in (directory / f"{scenario}.trace", directory / f"{scenario}.trace.gz"):
            if candidate.exists():
                return candidate
    return None


def _read(path: Path) -> str:
    if path.suffix == ".gz":
        return gzip.decompress(path.read_bytes()).decode("utf-8", "replace")
    return path.read_text(encoding="utf-8", errors="replace")


def attempts(report: Any) -> int:
    """Every connect the trace holds that is not the database's unix socket.

    An attempt is a destination, not a success: a connect that failed is still an attempt, which is
    the whole point of reading the trace rather than the application's account of itself.
    """
    return sum(1 for call in report.calls if call.syscall == "connect" and call.family != "AF_UNIX")


def assemble(*, trace_dirs: list[Path], run_id: str, commit: str) -> dict[str, Any]:
    """The capture, or a refusal naming the scenario whose trace is missing."""
    from pipe import canary

    if not run_id or not commit:
        raise SystemExit("the capture must name the run and the commit it came from")
    scenarios: list[dict[str, Any]] = []
    for scenario in SCENARIOS:
        path = _trace_for(scenario, trace_dirs)
        if path is None:
            raise SystemExit(f"no trace for {scenario} under {[str(d) for d in trace_dirs]}")
        text = _read(path)
        report = canary.classify(text)
        answer = canary.verdict(report)
        scenarios.append({
            "id": scenario,
            "trace_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "attempt_count": attempts(report),
            "report": {"passed": bool(answer["passed"]), "destinations": list(report.destinations),
                       "message": answer["message"]},
        })
    return {"schema_version": 1, "ci_run_id": run_id, "commit": commit, "scenarios": scenarios}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--artifact-dir", required=True, type=Path)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--out", default=None, type=Path)
    args = parser.parse_args(argv)
    root = args.artifact_dir
    trace_dirs = sorted(p for p in (root / "traces").glob("*") if p.is_dir())
    capture = assemble(trace_dirs=trace_dirs, run_id=args.run_id, commit=args.commit)
    out = args.out or (root / CAPTURE_FILE)
    out.write_text(json.dumps(capture, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(capture, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
