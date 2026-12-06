#!/usr/bin/env python3
"""A threshold gate with a real exit code.

Round 3's threshold gates were ``$`` pseudo-commands that took 0 ms and always
passed. This is the command those gates now run: it reads the coverage report the
coverage gate wrote in this same run, finds the module, and exits non-zero when the
number is below the threshold. ``--percent`` exists so a test can prove it fails at
89 against a threshold of 90 without building a fake coverage file.

    python3 scripts/check_threshold.py --coverage-xml coverage.xml --module state.py --min 90
    python3 scripts/check_threshold.py --percent 89 --min 90    # exits 1
"""
from __future__ import annotations

import argparse
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def percent_from_coverage(path: Path, module: str) -> int | None:
    if not path.exists():
        return None
    root = ET.parse(path).getroot()
    for element in root.iter("class"):
        filename = element.get("filename") or element.get("name") or ""
        if Path(filename).name == module:
            rate = element.get("line-rate")
            if rate is None:
                return None
            return round(float(rate) * 100)
    return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--coverage-xml", default=None)
    parser.add_argument("--module", default=None)
    parser.add_argument("--min", type=int, required=True)
    parser.add_argument("--percent", type=int, default=None,
                        help="check a literal number instead of a coverage report (self-test)")
    options = parser.parse_args()

    if options.percent is not None:
        value: int | None = options.percent
        source = "literal --percent"
    elif options.coverage_xml and options.module:
        value = percent_from_coverage(Path(options.coverage_xml), options.module)
        source = f"{options.coverage_xml} ({options.module})"
    else:
        print("need --percent, or --coverage-xml with --module", file=sys.stderr)
        return 2

    if value is None:
        print(f"threshold gate: no coverage for {options.module} in {options.coverage_xml}", file=sys.stderr)
        print("FAIL: a module with no measurement cannot pass a coverage threshold")
        return 1
    ok = value >= options.min
    print(f"threshold gate: {options.module or 'literal'} = {value}% against {options.min}% "
          f"(source: {source})")
    print("PASS" if ok else f"FAIL: {value}% is below the {options.min}% threshold")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
