"""One parser for the array text form, checked where a copy would live.

The parser's own tests prove it parses; they cannot prove that no other module parses the same
field, because a second copy is a copy and it compiles. These checks read the source tree.

Two shapes are refused, and each has its own check:

1. A module that carries its own parser of the Postgres array text form, rather than importing
   ``pipe.pgvalues``. This is the shape that produced three copies of the same four lines.
2. A module that tests membership against the raw column value, which is a substring test: it
   answered ``public`` inside ``{public_sector}`` as allowed, and it only looked correct because no
   data class name is part of another in today's closed enum.

What these checks cannot see, stated rather than implied: a membership test written against a
variable that already holds the raw value under an unrelated name (``value = row["..."]`` then
``name in value``), and a parser written without the brace literal these rules look for. The
checks catch the shapes this codebase actually produced; they are not a proof that no other shape
exists.
"""
from __future__ import annotations

import re
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "pipe"
PARSER = "pgvalues.py"

# A line that parses the brace form itself: the literal, or the slice that strips the braces.
OWN_PARSER = re.compile(r"""strip\(\s*["']\{\}["']\s*\)|\[\s*1\s*:\s*-\s*1\s*\]\s*\.\s*split""")
# A membership test against the column itself rather than against a parsed list.
RAW_MEMBERSHIP = re.compile(
    r"""\bin\s+[A-Za-z_][\w\.]*\s*\[\s*["']allowed_data_classes["']\s*\]"""
    r"""|\bin\s+[A-Za-z_][\w\.]*\.get\(\s*["']allowed_data_classes["']""")


def _modules() -> list[Path]:
    return sorted(path for path in SRC.rglob("*.py") if path.name != PARSER)


def _offenders(pattern: re.Pattern[str]) -> list[str]:
    found: list[str] = []
    for path in _modules():
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if pattern.search(line) and not line.lstrip().startswith("#"):
                found.append(f"{path.relative_to(SRC.parent.parent)}:{number}: {line.strip()}")
    return found


def test_only_one_module_parses_the_array_text_form() -> None:
    offenders = _offenders(OWN_PARSER)
    assert offenders == [], (
        "these lines parse the Postgres array text form outside pipe/pgvalues.py; import it "
        "instead:\n" + "\n".join(offenders))


def test_no_module_tests_membership_against_the_raw_column() -> None:
    offenders = _offenders(RAW_MEMBERSHIP)
    assert offenders == [], (
        "these lines test membership against the raw column value, which is a substring test; "
        "use pipe.pgvalues.allows:\n" + "\n".join(offenders))


def test_the_parser_handles_every_shape_the_driver_returns() -> None:
    from pipe import pgvalues

    assert pgvalues.as_list("{synthetic,public}") == ["synthetic", "public"]
    assert pgvalues.as_list('{"a,b",c}') == ["a,b", "c"], "a quoted element may hold a comma"
    assert pgvalues.as_list("{}") == []
    assert pgvalues.as_list(["public"]) == ["public"]
    assert pgvalues.as_list(None) == []
    assert pgvalues.data_classes("{public,synthetic}") == ["public", "synthetic"]
    assert pgvalues.allows("{public_sector}", "public") is False
    assert pgvalues.allows("{synthetic,public}", "public") is True
