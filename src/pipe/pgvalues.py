"""One parser for the column values psycopg hands back in two shapes.

An enum array arrives from the driver as its Postgres text form, ``{synthetic,public}``, and a
column that is sometimes a list is sometimes that text. Testing membership against the text is a
substring test, not a membership test, so every module that read the value used to carry its own
small parser and one of them tested the raw string instead. This module is the only place that
knows the text form: the rest import it.

The parsing rule is deliberately literal rather than clever. A brace-wrapped value is split on
commas, an element may be double-quoted (Postgres quotes an element that contains a comma, a brace
or a quote), and quotes are stripped. Anything else is returned as the one element it is.
"""
from __future__ import annotations

from typing import Any


def _split_literal(text: str) -> list[str]:
    inner = text.strip()
    if not (inner.startswith("{") and inner.endswith("}")):
        return [inner] if inner else []
    body = inner[1:-1]
    if not body:
        return []
    parts: list[str] = []
    current: list[str] = []
    quoted = False
    index = 0
    while index < len(body):
        char = body[index]
        if char == "\\" and quoted and index + 1 < len(body):
            current.append(body[index + 1])
            index += 2
            continue
        if char == '"':
            quoted = not quoted
        elif char == "," and not quoted:
            parts.append("".join(current))
            current = []
        else:
            current.append(char)
        index += 1
    parts.append("".join(current))
    return [part for part in parts if part]


def as_list(value: Any) -> list[str]:
    """An array column as a list of strings, whichever way the driver hands it back."""
    if value is None:
        return []
    if isinstance(value, str):
        return _split_literal(value)
    if isinstance(value, (list, tuple, set)):
        return [str(item) for item in value]
    return [str(value)]


def data_classes(value: Any) -> list[str]:
    """A provider's allowed data classes as a sorted list, whatever shape the driver returned."""
    return sorted(as_list(value))


def allows(value: Any, data_class: str) -> bool:
    """Whether an allow-list admits one data class, as membership and not as text.

    ``data_class in "{public_sector}"`` is true for ``public`` and that is a widened data boundary
    nobody wrote down. The list is parsed first, so the answer is about the classes and not about
    the characters.
    """
    return data_class in as_list(value)
