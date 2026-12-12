#!/usr/bin/env python3
"""Run the bake-off against an activated provider, and print the table it measured.

This is the command that spends the free tier. It makes live calls through the production path, so it
needs the provider's credential in the environment (the transport refuses a provider it cannot
authenticate to), the process opt-in (PIPE_ALLOW_LIVE_PROVIDER=1), and an activated provider whose
terms row is reviewed. Nothing here buys capacity: the free tier's daily limit governs how many tasks
fit, and a run that hits it stops and says so.

    PIPE_DSN=... GROQ_API_KEY="$(cat <vault file>)" PIPE_ALLOW_LIVE_PROVIDER=1 \
      python scripts/run_bakeoff.py --provider groq --models groq-llama-v1 --tasks requirements,design

The table is printed and the measurements are in bakeoff_result; the tier label comes from the
recorded floors and is refused when they are absent.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pipe import bakeoff, db  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", required=True, help="an activated provider")
    parser.add_argument("--models", required=True, help="comma-separated model ids from the registry")
    parser.add_argument("--tasks", required=True, help="comma-separated stage keys")
    parser.add_argument("--project", default=None, help="project id; the only project if omitted")
    parser.add_argument("--measured-on", default=None, help="YYYY-MM-DD, default today")
    parser.add_argument("--max-output-tokens", type=int, default=1024)
    parser.add_argument("--runs", type=int, default=2,
                        help="runs per task; the record needs two consecutive runs for T1")
    parser.add_argument("--prompt-file", default=None,
                        help="the prompt to send; a short synthetic prompt is used when omitted")
    args = parser.parse_args()

    prompt_text = ("ROLE\nYou are a stage author. Answer only in the given schema.\n"
                   if args.prompt_file is None
                   else Path(args.prompt_file).read_text(encoding="utf-8"))
    models = [part.strip() for part in args.models.split(",") if part.strip()]
    tasks = [part.strip() for part in args.tasks.split(",") if part.strip()]
    with db.Database.from_env().autocommit() as conn:
        project = (db.q1(conn, "SELECT * FROM project WHERE id = %s", (args.project,))
                   if args.project
                   else db.q1(conn, "SELECT * FROM project ORDER BY created_at LIMIT 1"))
        if project is None:
            print("REFUSED: no project to measure against; seed one first")
            return 1
        try:
            results = bakeoff.drive(conn, project=project, provider_id=args.provider,
                                    models=models, tasks=tasks, prompt_text=prompt_text,
                                    measured_on=args.measured_on,
                                    max_output_tokens=args.max_output_tokens,
                                    runs=args.runs, pace=bakeoff.pace)
        except bakeoff.BakeoffRefused as stopped:
            # A run that stopped early still has measurements worth printing: the tasks it did
            # measure are real, and hiding them behind a traceback helps nobody.
            print(f"the run stopped early: {stopped}")
            results = list(getattr(stopped, "results", []))
        for result in results:
            status = "pass" if result["passed"] else "FAIL"
            print(f"{result['model_id']} | {result['task']} | {status} | "
                  f"in {result['tokens_in']} out {result['tokens_out']}"
                  + (f" | {result['error']}" if result["error"] else ""))
        try:
            table = bakeoff.table(conn, measured_on=args.measured_on)
        except bakeoff.BakeoffRefused as refused:
            print(f"no table: {refused}")
            return 0
        print("\nmodel | tasks | runs | pass rate | tier | provisional | disagreements | "
              "tokens in | tokens out")
        waits = [r["waited"] for r in results if r.get("waited")]
        print(f"\n{len(waits)} wait(s) for the minute window, {sum(waits):.0f}s in total")
        for row in table:
            print(f"{row['model_id']} | {row['tasks']} | {row['runs']} | {row['pass_rate']:.3f} | "
                  f"{row['tier']} | {row['provisional']} | {len(row['disagreements'])} | "
                  f"{row['tokens_in']} | {row['tokens_out']}")
            for task, outcomes in row["outcomes"].items():
                print(f"    {task}: {' / '.join(outcomes)}")
            for reason in row["capped_by"]:
                print(f"    capped: {reason}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
