"""The browser worker's resume path, driven through a fake CLI instead of a real browser.

The worker shells out to the cloud-browser CLI, so the thing under test here is the driver: what
it does when an answer arrives, when the page says something that is not the requested JSON, and
what a second run does with the stages a first run already finished. A fake CLI answers the same
subcommands, so none of this needs a browser, a lease or a network.
"""
from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / "scripts" / "browser_worker.py"

FAKE = '''#!{python}
"""A stand-in for the cloud-browser CLI: same subcommands, canned answers."""
import json, os, sys
from pathlib import Path

mode = os.environ.get("FAKE_MODE", "good")
log = Path(os.environ["FAKE_LOG"])
args = sys.argv[1:]
command = args[0] if args else ""
payload = json.loads(Path(os.environ["FAKE_ANSWER"]).read_text()) if os.environ.get("FAKE_ANSWER") else {{}}

def note(what, extra=""):
    with log.open("a") as handle:
        handle.write(json.dumps({{"command": what, "extra": extra}}) + "\\n")

if command == "cloud_browser_scheduler":
    print(json.dumps({{"lease_id": "L-fake", "tab_id": 1}}))
elif command == "cloud_browser" and args[1] == "navigate":
    note("navigate")
elif command == "cloud_browser" and args[1] == "read-page":
    note("read-page")
    print('textbox "Ask ChatGPT" [ref=n11]')
    print('button "Send" [ref=n39]')
elif command == "cloud_browser" and args[1] == "form-input":
    prompt = sys.stdin.read()
    note("form-input", prompt[:40])
elif command == "cloud_browser" and args[1] == "click":
    note("click")
elif command == "cloud_browser" and args[1] == "execute-js":
    note("execute-js")
    if mode == "good":
        print("Where should we begin?\\n\\nChatGPT said:\\n" + json.dumps(payload)
              + "\\n\\nDo you like this personality?\\n\\nChatGPT is AI and can make mistakes")
    elif mode == "refusal":
        print("ChatGPT said:\\nYou've reached the limit for this model today. Try again later."
              "\\n\\nChatGPT is AI and can make mistakes")
    else:
        print("Where should we begin?")
else:
    print("unexpected", args, file=sys.stderr)
    raise SystemExit(2)
'''


def _fake(tmp_path: Path) -> Path:
    path = tmp_path / "fake-tools"
    path.write_text(FAKE.format(python=sys.executable))
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


def _run(tmp_path: Path, run_dir: Path, stages: list[dict], mode: str = "good",
         answer: dict | None = None) -> subprocess.CompletedProcess:
    stages_path = tmp_path / "stages.json"
    stages_path.write_text(json.dumps(stages))
    for stage in stages:
        Path(stage["prompt"]).parent.mkdir(parents=True, exist_ok=True)
        Path(stage["prompt"]).write_text(f"prompt for {stage['name']}\n")
    env = dict(os.environ)
    env["FAKE_MODE"] = mode
    env["FAKE_LOG"] = str(tmp_path / "calls.jsonl")
    env["FAKE_ANSWER"] = str(tmp_path / "answer.json")
    (tmp_path / "answer.json").write_text(json.dumps(answer or {"summary": "ok", "screens": 3}))
    (tmp_path / "calls.jsonl").write_text("")
    return subprocess.run([sys.executable, str(WORKER), "--tools", str(_fake(tmp_path)),
                           "--run-dir", str(run_dir), "--stages", str(stages_path),
                           "--expect-json", "--timeout", "1", "--lease-id", "L-fake",
                           "--tab-id", "1"],
                          capture_output=True, text=True, env=env)


def _calls(tmp_path: Path) -> list[dict]:
    text = (tmp_path / "calls.jsonl").read_text().strip()
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def test_every_stage_answers_and_the_run_is_green(tmp_path) -> None:
    run_dir = tmp_path / "run"
    stages = [{"name": "requirements", "prompt": str(tmp_path / "p1.txt")},
              {"name": "architecture", "prompt": str(tmp_path / "p2.txt")}]
    finished = _run(tmp_path, run_dir, stages)
    assert finished.returncode == 0, finished.stderr
    progress = json.loads((run_dir / "progress.json").read_text())
    assert {name: row["status"] for name, row in progress["stages"].items()} == {
        "requirements": "done", "architecture": "done"}
    for name in ("requirements", "architecture"):
        assert json.loads((run_dir / name / "answer.json").read_text())["summary"] == "ok"
        assert "ChatGPT said" in (run_dir / name / "page.txt").read_text()


def test_a_second_run_skips_the_stages_already_answered(tmp_path) -> None:
    run_dir = tmp_path / "run"
    stages = [{"name": "requirements", "prompt": str(tmp_path / "p1.txt")},
              {"name": "architecture", "prompt": str(tmp_path / "p2.txt")}]
    assert _run(tmp_path, run_dir, stages).returncode == 0
    first = len([call for call in _calls(tmp_path) if call["command"] == "form-input"])
    assert first == 2
    again = _run(tmp_path, run_dir, stages)
    assert again.returncode == 0, again.stderr
    second = len([call for call in _calls(tmp_path) if call["command"] == "form-input"])
    assert second == 0, "a resumed run sent a prompt for a stage that was already answered"
    progress = json.loads((run_dir / "progress.json").read_text())
    assert all(row.get("resumed") for row in progress["stages"].values())


def test_an_answer_that_is_not_the_requested_json_fails_loudly_and_keeps_the_page(tmp_path) -> None:
    run_dir = tmp_path / "run"
    stages = [{"name": "requirements", "prompt": str(tmp_path / "p1.txt")}]
    finished = _run(tmp_path, run_dir, stages, mode="refusal")
    assert finished.returncode == 1
    assert "requirements" in finished.stderr and "not_the_requested_json" in finished.stderr
    assert not (run_dir / "requirements" / "answer.json").exists(), (
        "an unusable answer must not be written as an answer, or the next run would skip the stage")
    page = (run_dir / "requirements" / "page.txt").read_text()
    assert "reached the limit" in page, "the page text is the evidence of what the UI said"
    progress = json.loads((run_dir / "progress.json").read_text())
    assert progress["stages"]["requirements"]["status"] == "not_the_requested_json"


def test_a_stall_stops_the_run_at_the_stage_it_happened_on(tmp_path) -> None:
    run_dir = tmp_path / "run"
    stages = [{"name": "requirements", "prompt": str(tmp_path / "p1.txt")},
              {"name": "architecture", "prompt": str(tmp_path / "p2.txt")}]
    finished = _run(tmp_path, run_dir, stages, mode="silent")
    assert finished.returncode == 1
    progress = json.loads((run_dir / "progress.json").read_text())
    assert list(progress["stages"]) == ["requirements"], (
        "the run stops at the stall and names it, rather than reporting a clean partial run")
    assert progress["stages"]["requirements"]["status"] == "stalled"
    assert not (run_dir / "architecture").exists()


FAKE_WORKER = '''#!{python}
"""A stand-in for the browser worker: writes the result file the adapter reads."""
import json, os, sys
from pathlib import Path

args = sys.argv[1:]
prompt = Path(args[args.index("--prompt-file") + 1]).read_text()
out = Path(args[args.index("--out") + 1])
mode = os.environ.get("FAKE_WORKER_MODE", "good")
payload = {{"summary": "ok", "screens": 2}}
if mode == "good":
    out.write_text(json.dumps({{"text": json.dumps(payload), "complete": True,
                               "page_text": "ChatGPT said: " + json.dumps(payload)}}))
elif mode == "refusal":
    out.write_text(json.dumps({{"text": "", "complete": False,
                               "page_text": "ChatGPT said: You've reached the limit today."}}))
elif mode == "not_json":
    out.write_text(json.dumps({{"text": "I cannot help with that.", "complete": True,
                               "page_text": "ChatGPT said: I cannot help with that."}}))
Path(out.parent / "prompt-seen.txt").write_text(prompt)
'''


def _fake_worker(tmp_path: Path) -> Path:
    path = tmp_path / "fake-worker"
    path.write_text(FAKE_WORKER.format(python=sys.executable))
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


def _request():
    from pipe.adapters.base import Request

    return Request(model_id="browser-chat", system_prompt="ROLE: author", context='{"prd": "x"}',
                   response_schema={"type": "object"}, max_output_tokens=256)


def test_a_browser_answer_comes_back_as_a_response_with_no_usage(monkeypatch, tmp_path) -> None:
    import hashlib

    from pipe.adapters.browser import BrowserAdapter

    monkeypatch.setenv("PIPE_BROWSER_WORKER", str(_fake_worker(tmp_path)))
    response = BrowserAdapter().call(_request())
    assert response.parsed == {"summary": "ok", "screens": 2}
    assert response.usage.status == "missing", (
        "the web UI reports no tokens, so usage is missing rather than a zero that reconciles")
    assert response.usage.input_tokens is None and response.usage.output_tokens is None
    assert response.provider_request_id is None
    expected = hashlib.sha256(b'ROLE: author\n\n{"prd": "x"}').hexdigest()
    assert response.context_pack_hash == expected


def test_a_refusal_is_a_malformed_answer_carrying_the_page(monkeypatch, tmp_path) -> None:
    from pipe.adapters.base import MalformedResponse
    from pipe.adapters.browser import BrowserAdapter

    monkeypatch.setenv("PIPE_BROWSER_WORKER", str(_fake_worker(tmp_path)))
    monkeypatch.setenv("FAKE_WORKER_MODE", "refusal")
    with pytest.raises(MalformedResponse) as refused:
        BrowserAdapter().call(_request())
    assert "reached the limit" in str(refused.value), (
        "the page text is the evidence; a refusal that drops it leaves nothing to read")


def test_an_answer_that_is_not_json_is_refused_rather_than_passed_through(
        monkeypatch, tmp_path) -> None:
    from pipe.adapters.base import MalformedResponse
    from pipe.adapters.browser import BrowserAdapter

    monkeypatch.setenv("PIPE_BROWSER_WORKER", str(_fake_worker(tmp_path)))
    monkeypatch.setenv("FAKE_WORKER_MODE", "not_json")
    with pytest.raises(MalformedResponse, match="not JSON"):
        BrowserAdapter().call(_request())


def test_an_unconfigured_worker_is_dormant_and_dials_nothing(monkeypatch) -> None:
    from pipe.adapters.base import DormantAdapter
    from pipe.adapters.browser import BrowserAdapter

    monkeypatch.delenv("PIPE_BROWSER_WORKER", raising=False)
    with pytest.raises(DormantAdapter, match="PIPE_BROWSER_WORKER"):
        BrowserAdapter().call(_request())


def test_the_browser_path_constructs_no_transport(monkeypatch, tmp_path) -> None:
    from pipe.adapters import transport as transport_mod
    from pipe.adapters.browser import BrowserAdapter

    monkeypatch.setenv("PIPE_BROWSER_WORKER", str(_fake_worker(tmp_path)))
    before = len(transport_mod.CONSTRUCTIONS)
    BrowserAdapter().call(_request())
    assert len(transport_mod.CONSTRUCTIONS) == before, (
        "a stage served by the browser worker must not build an HTTP transport")
