"""M2 step 10: what the request names itself, and where the credential comes from.

Both assertions are here because the first live call found them the hard way. The adapter sent
no User-Agent, so Cloudflare answered HTTP 403 "error code: 1010" before the request ever
reached the provider; and the only credential path was an environment variable nothing had set,
which is how a key ended up being carried by hand. The User-Agent assertion is parametrised over
``adapters.IMPLEMENTED`` rather than written once against a shared helper, so an adapter added
later that forgets the header fails here by its own name.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from pipe import adapters, paths, secrets
from pipe.adapters.base import USER_AGENT, Request

REQUEST = Request(
    model_id="openai/gpt-oss-120b",
    system_prompt="You are a stage author.",
    context='{"prd": "synthetic"}',
    response_schema={"type": "object", "properties": {"summary": {"type": "string"}},
                     "required": ["summary"], "additionalProperties": False},
    max_output_tokens=64,
)

# The headers a site in front of a provider refuses. The first one is the one that was measured.
DEFAULT_HEADERS = ("Python-urllib", "python-urllib", "python-requests", "aiohttp", "curl/")


def _headers(provider_key: str) -> dict[str, str]:
    prepared = adapters.build(provider_key).prepare(REQUEST)
    return {name.lower(): value for name, value in prepared.headers.items()}


@pytest.mark.parametrize("provider_key", sorted(adapters.IMPLEMENTED))
def test_the_request_names_itself_on_the_wire(provider_key: str) -> None:
    """No adapter may send a default User-Agent: api.groq.com answers it with 403 1010."""
    headers = _headers(provider_key)
    assert "user-agent" in headers, f"{provider_key} sends no User-Agent at all"
    assert headers["user-agent"].strip(), f"{provider_key} sends an empty User-Agent"
    assert not any(headers["user-agent"].startswith(prefix) for prefix in DEFAULT_HEADERS), (
        f"{provider_key} sends {headers['user-agent']!r}, which is a default a site refuses")
    assert headers["user-agent"] == USER_AGENT


def test_an_adapter_can_still_override_the_header() -> None:
    """The constant is a default, not a lock; extra_headers is the way past it."""
    adapter = adapters.build("groq")
    adapter.extra_headers = {"user-agent": "something-else/1"}
    assert _headers_for(adapter)["user-agent"] == "something-else/1"


def _headers_for(adapter: object) -> dict[str, str]:
    prepared = adapter.prepare(REQUEST)  # type: ignore[attr-defined]
    return {name.lower(): value for name, value in prepared.headers.items()}


def _write_secret(root: Path, name: str, value: str) -> Path:
    directory = root / secrets.SECRETS_DIR
    directory.mkdir(parents=True, exist_ok=True)
    file = directory / f"{name.lower()}.env"
    file.write_text(f"# local only, gitignored\n\n{name}={value}\n", encoding="utf-8")
    return file


def test_the_environment_wins_when_both_are_present(monkeypatch, tmp_path) -> None:
    _write_secret(tmp_path, "GROQ_API_KEY", "from-file")
    monkeypatch.setenv("GROQ_API_KEY", "from-env")
    assert secrets.credential("GROQ_API_KEY", tmp_path) == "from-env"


def test_the_file_is_used_when_the_environment_is_empty(monkeypatch, tmp_path) -> None:
    _write_secret(tmp_path, "GROQ_API_KEY", "from-file")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    assert secrets.credential("GROQ_API_KEY", tmp_path) == "from-file"


def test_a_missing_file_is_not_an_empty_credential(monkeypatch, tmp_path) -> None:
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    assert secrets.credential("GROQ_API_KEY", tmp_path) is None


def test_the_adapter_takes_its_credential_from_the_file(monkeypatch, tmp_path) -> None:
    _write_secret(tmp_path, "GROQ_API_KEY", "from-file")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setattr(paths, "ROOT", tmp_path)
    assert _headers("groq")["authorization"] == "Bearer from-file"


def test_the_secrets_directory_is_gitignored() -> None:
    """The file that holds a key must be covered by the repository's own ignore rule."""
    if not (Path(paths.ROOT) / ".git").exists():
        pytest.skip("not a git checkout")
    result = subprocess.run(
        ["git", "-C", str(paths.ROOT), "check-ignore", "-v",
         f"{secrets.SECRETS_DIR}/groq_api_key.env"],
        capture_output=True, text=True)
    assert result.returncode == 0, "the secrets directory is not ignored; a key could be committed"
    assert "var/" in result.stdout


def test_the_secret_scan_bites_on_a_planted_key_and_does_not_print_it(tmp_path) -> None:
    """A scanner that never matches is decoration, so this plants one and reads the verdict."""
    planted = Path(paths.ROOT) / "var" / "secret-scan-selftest.json"
    planted.parent.mkdir(parents=True, exist_ok=True)
    fake = "gsk_" + "A1b2C3d4E5f6G7h8I9j0" * 3
    planted.write_text('{"planted": "' + fake + '"}\n', encoding="utf-8")
    try:
        result = subprocess.run(
            [sys.executable, "scripts/secret_scan.py", "--json"],
            cwd=str(paths.ROOT), capture_output=True, text=True)
        assert result.returncode == 1, "the scanner did not fail on a planted credential"
        payload = json.loads(result.stdout)
        assert payload["clean"] is False
        paths_hit = {hit["path"] for hit in payload["hits"]}
        assert "var/secret-scan-selftest.json" in paths_hit
        assert fake not in result.stdout, "the scanner printed the value it found"
    finally:
        planted.unlink(missing_ok=True)


def test_the_secret_scan_accounts_for_every_file_it_walks(tmp_path) -> None:
    """Every file ends in exactly one state: scanned, skipped with a reason, or allowed.

    The proof cannot be that some tree happens to contain a binary file: a tree with none would
    pass silently and the reporting could disappear without a test going red. So three files are
    planted, one per state that is not "scanned", and each has to be named.
    """
    binary = Path(paths.ROOT) / "var" / "secret-scan-skip-binary-selftest.md"
    large = Path(paths.ROOT) / "var" / "secret-scan-skip-large-selftest.txt"
    excluded = Path(paths.ROOT) / "var" / "secret-scan-skip-suffix-selftest.bin"
    binary.parent.mkdir(parents=True, exist_ok=True)
    try:
        binary.write_bytes(b"\x00\x01not text\n")
        large.write_text("x" * 5_000_001, encoding="utf-8")
        excluded.write_bytes(b"not an evidence suffix\n")
        result = subprocess.run([sys.executable, "scripts/secret_scan.py", "--json"],
                                cwd=str(paths.ROOT), capture_output=True, text=True)
        payload = json.loads(result.stdout)
        skipped = {entry["path"]: entry["reason"] for entry in payload["skipped"]}
        assert skipped["var/secret-scan-skip-binary-selftest.md"] == "binary"
        assert "larger than" in skipped["var/secret-scan-skip-large-selftest.txt"]
        assert "not an evidence suffix" in skipped["var/secret-scan-skip-suffix-selftest.bin"], (
            "a file the suffix list excludes must be named, not walked past")
        assert payload["skipped_count"] == len(skipped)

        printed = subprocess.run([sys.executable, "scripts/secret_scan.py"],
                                 cwd=str(paths.ROOT), capture_output=True, text=True)
        for path, reason in skipped.items():
            assert f"skipped {path}: {reason}" in printed.stdout, (path, printed.stdout[-2000:])
    finally:
        for planted in (binary, large, excluded):
            planted.unlink(missing_ok=True)


def test_the_secret_scan_allows_a_false_positive_only_by_path_line_and_pattern(tmp_path) -> None:
    planted = Path(paths.ROOT) / "var" / "secret-scan-allow-selftest.json"
    planted.parent.mkdir(parents=True, exist_ok=True)
    fake = "gsk_" + "Z9y8X7w6V5u4T3s2R1q0" * 3
    planted.write_text('{"line_one": "' + fake + '"}\n', encoding="utf-8")
    try:
        hit = subprocess.run([sys.executable, "scripts/secret_scan.py", "--json"],
                             cwd=str(paths.ROOT), capture_output=True, text=True)
        entry = json.loads(hit.stdout)["hits"][0]
        allowed = f"{entry['path']}:{entry['line']}:{entry['pattern']}"
        passed = subprocess.run([sys.executable, "scripts/secret_scan.py", "--json",
                                 "--allow", allowed], cwd=str(paths.ROOT),
                                capture_output=True, text=True)
        assert passed.returncode == 0, "an allowlist entry naming path, line and pattern did not clear it"
        wrong = subprocess.run([sys.executable, "scripts/secret_scan.py", "--json",
                                "--allow", f"{entry['path']}:1:jwt"], cwd=str(paths.ROOT),
                               capture_output=True, text=True)
        assert wrong.returncode == 1, "an allowlist entry naming the wrong pattern cleared a hit"
    finally:
        planted.unlink(missing_ok=True)
