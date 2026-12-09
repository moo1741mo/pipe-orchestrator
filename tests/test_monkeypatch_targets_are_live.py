"""A patch that no longer intercepts is worse than a failing test.

591a65a moved the transport from urllib.request.urlopen to its own build_opener, and six tests kept
patching urlopen. One failed loudly. Five passed, because the call still failed for another reason,
so the suite looked like coverage while asserting nothing.

The rule, mechanically: a patch on an attribute of a module under test must still be reachable, in
that the module still references the attribute; a patch on a stdlib attribute must be referenced by
the code under src/, which is the only place that can make the patch matter. This is the half of
the lesson a machine can check. The other half, an assertion a different failure would also
satisfy, can only be cured by asserting the identity of the failure rather than its category.
"""
from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"


def _imported_modules(text: str) -> dict[str, str]:
    """Local name -> module path, for the names a test file could patch through."""
    names: dict[str, str] = {}
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names[alias.asname or alias.name.split(".")[0]] = alias.name
        elif isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                names[alias.asname or alias.name] = f"{node.module}.{alias.name}"
    return names


def _module_file(dotted: str) -> Path | None:
    """The file a pipe.* name lives in, or None when it is not part of this tree."""
    if not dotted.startswith("pipe"):
        return None
    relative = dotted.split(".")
    candidate = SRC.joinpath(*relative).with_suffix(".py")
    if candidate.exists():
        return candidate
    package = SRC.joinpath(*relative, "__init__.py")
    return package if package.exists() else None


def _path_pieces(node: ast.AST) -> list[str]:
    """["tests", "mutation", "run_mutations.py"] from ROOT / "tests" / "mutation" / "run_mutations.py"."""
    pieces: list[str] = []
    while isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        right = node.right
        if isinstance(right, ast.Constant) and isinstance(right.value, str):
            pieces.append(right.value)
        node = node.left
    return list(reversed(pieces))


def _loaded_modules(text: str) -> dict[str, Path]:
    """Names bound by `x = _load("name", ROOT / "scripts" / "name.py")`, so their patches resolve."""
    loaded: dict[str, Path] = {}
    for node in ast.walk(ast.parse(text)):
        if not (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name) and isinstance(node.value, ast.Call)):
            continue
        call = node.value
        if not call.args or not isinstance(call.args[0], ast.Constant):
            continue
        if not isinstance(call.args[0].value, str):
            continue
        candidates = [ROOT / "scripts" / f"{call.args[0].value}.py",
                      ROOT / "src" / "pipe" / f"{call.args[0].value}.py"]
        # the path argument may name a file whose module name differs from the load name, as
        # _load("run_mutations_under_test", ROOT / "tests" / "mutation" / "run_mutations.py") does
        for argument in call.args[1:]:
            pieces = _path_pieces(argument)
            if pieces and pieces[-1].endswith(".py"):
                candidates.append(ROOT.joinpath(*pieces))
        for candidate in candidates:
            if candidate.exists():
                loaded[node.targets[0].id] = candidate
                break
    return loaded


def _dotted(node: ast.AST) -> str | None:
    """`urllib.request` from `urllib.request`, and from an attribute chain."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        inner = _dotted(node.value)
        return f"{inner}.{node.attr}" if inner else None
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _patched_sites(path: Path) -> list[tuple[int, str, str, Path | None]]:
    text = path.read_text(encoding="utf-8")
    imports = _imported_modules(text)
    loaded = _loaded_modules(text)
    sites: list[tuple[int, str, str, Path | None]] = []
    for node in ast.walk(ast.parse(text)):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "setattr" and len(node.args) >= 2):
            continue
        dotted = _dotted(node.args[0])
        if dotted is None:
            continue
        # two spellings: setattr(module, "name", value), and setattr("module.name", value) where
        # the attribute is inside the string and args[1] is the replacement, not a name
        if isinstance(node.args[0], ast.Constant):
            name = ast.Constant(value=dotted.rsplit(".", 1)[-1])
            dotted = dotted.rsplit(".", 1)[0]
        else:
            name = node.args[1]
            if not (isinstance(name, ast.Constant) and isinstance(name.value, str)):
                continue
            head = dotted.split(".")[0]
            if head in loaded:
                sites.append((node.lineno, dotted, name.value, loaded[head]))
                continue
            dotted = imports.get(head, head) + ("." + dotted.split(".", 1)[1] if "." in dotted else "")
        sites.append((node.lineno, dotted, name.value, None))
    return sites


def _src_text() -> str:
    return "\n".join(path.read_text(encoding="utf-8") for path in SRC.rglob("*.py"))


def test_every_patch_still_reaches_the_code_it_claims_to_intercept() -> None:
    src_text = _src_text()
    checked = 0
    dead: list[str] = []
    for path in sorted((ROOT / "tests").rglob("*.py")):
        if "__pycache__" in str(path):
            continue
        for line, dotted, name, loaded_file in _patched_sites(path):
            module = loaded_file or _module_file(dotted)
            if module is not None:
                checked += 1
                if name not in module.read_text(encoding="utf-8"):
                    dead.append(f"{path.relative_to(ROOT)}:{line} patches {dotted}.{name}, which "
                                f"that module no longer mentions")
                continue
            checked += 1
            if name not in src_text:
                dead.append(f"{path.relative_to(ROOT)}:{line} patches {dotted}.{name}, which no "
                            f"module under src/ references")
    assert checked >= 50, (
        f"only {checked} patch sites were resolved, so this test is checking almost nothing")
    assert dead == [], "a patch that no longer intercepts proves nothing:\n" + "\n".join(dead)
