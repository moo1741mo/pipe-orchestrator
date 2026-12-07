"""Check a GitHub Actions workflow for expression contexts used where GitHub does not allow them.

Why this exists: a workflow-level `env:` that referenced `runner.temp` parsed as valid YAML, passed
a hand-written proof that ran the step's script under bash, and then failed on the hosted side with
"Unrecognized named-value: 'runner'": the file never validated and no job was created. YAML parsing
proves the file is YAML; it proves nothing about which contexts an expression may use where. This
check is the narrow, offline half of the answer, and `make workflow-lint` also runs actionlint when
it can fetch it, which checks far more.

What it checks: every `${{ ... }}` expression in a scope where the contexts are limited, against the
context list GitHub documents for that scope. It is deliberately narrower than actionlint: it knows
the scopes below and nothing else, so an unfamiliar key is not checked rather than being guessed at.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import yaml

# The contexts GitHub allows per scope, from the contexts availability table. A scope not listed
# here is not checked, which is the honest limit of this check.
CONTEXTS = {
    "workflow_env": {"github", "inputs", "secrets", "vars"},
    "job_env": {"github", "inputs", "matrix", "needs", "secrets", "strategy", "vars"},
    "job_if": {"github", "inputs", "needs", "vars"},
    "runs_on": {"github", "inputs", "vars"},
    "job_name": {"github", "inputs", "matrix", "needs", "strategy", "vars"},
    "job_timeout": {"github", "inputs", "matrix", "needs", "strategy", "vars"},
}

SCOPE_BY_PATH = {
    ("env",): "workflow_env",
    ("jobs", "*", "env"): "job_env",
    ("jobs", "*", "if"): "job_if",
    ("jobs", "*", "runs-on"): "runs_on",
    ("jobs", "*", "name"): "job_name",
    ("jobs", "*", "timeout-minutes"): "job_timeout",
}


def _scope(path: tuple[str, ...]) -> str | None:
    for pattern, scope in SCOPE_BY_PATH.items():
        if len(pattern) == len(path) and all(p == "*" or p == a for p, a in zip(pattern, path, strict=False)):
            return scope
    return None


def _contexts_in(text: str) -> list[str]:
    """The context names an expression refers to: the identifier before a dot."""
    names: list[str] = []
    rest = text
    while "${{" in rest:
        _, _, after = rest.partition("${{")
        expression, _, rest = after.partition("}}")
        for token in expression.replace("(", " ").replace(")", " ").replace("[", " ").replace("]", " ").split():
            if "." in token:
                name = token.split(".", 1)[0].strip("'\"!,&|: ")
                if name and name[0].isalpha() and name not in names:
                    names.append(name)
    return names


def _check(node: yaml.ScalarNode, scope: str, findings: list[str], source: str) -> None:
    if not isinstance(node.value, str) or "${{" not in node.value:
        return
    allowed = CONTEXTS[scope]
    for name in _contexts_in(node.value):
        if name not in allowed:
            findings.append(
                f"{source}:{node.start_mark.line + 1}:{node.start_mark.column + 1}: "
                f"context {name!r} is not allowed in {scope.replace('_', ' ')}; "
                f"available contexts are {', '.join(sorted(allowed))}")


def _walk(node: Any, path: tuple[str, ...], findings: list[str], source: str) -> None:
    if isinstance(node, yaml.MappingNode):
        # The scope belongs to the mapping, and applies to the scalar values directly under it:
        # env: {KEY: ${{ ... }}} is checked, and a nested mapping under it is not.
        scope = _scope(path)
        for key_node, value_node in node.value:
            key = key_node.value if isinstance(key_node, yaml.ScalarNode) else "?"
            if scope and isinstance(value_node, yaml.ScalarNode):
                _check(value_node, scope, findings, source)
            _walk(value_node, (*path, str(key)), findings, source)
    elif isinstance(node, yaml.SequenceNode):
        for item in node.value:
            _walk(item, (*path, "*"), findings, source)


def check_text(text: str, source: str = "<text>") -> list[str]:
    findings: list[str] = []
    root = yaml.compose(text)
    if root is not None:
        _walk(root, (), findings, source)
    return findings


def check_file(path: Path) -> list[str]:
    return check_text(path.read_text(encoding="utf-8"), str(path))


def _workflow_files(argument: str) -> list[Path]:
    path = Path(argument)
    if path.is_dir():
        return sorted(p for pattern in ("*.yml", "*.yaml") for p in path.glob(pattern))
    return [path]


def main(argv: list[str]) -> int:
    paths = [p for argument in (argv[1:] or [".github/workflows"])
             for p in _workflow_files(argument)]
    if not paths:
        print("workflow-lint: no workflow files found", file=sys.stderr)
        return 2
    findings: list[str] = []
    for path in paths:
        findings.extend(check_file(path))
    for finding in findings:
        print(finding)
    if findings:
        print(f"workflow-lint: {len(findings)} finding(s)")
        return 1
    print(f"workflow-lint: {len(paths)} workflow file(s), no expression context used out of scope")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
