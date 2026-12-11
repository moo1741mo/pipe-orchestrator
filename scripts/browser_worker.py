#!/usr/bin/env python3
"""One real model call through a signed-in chatgpt.com session in the cloud browser.

This is a development driver, and it says so rather than pretending to be an adapter:

* it is **not an API adapter**. There is no API key here, no HTTP wire shape and no provider
  usage numbers. The model is reached by typing into the web UI and reading the answer back,
  which is slower, fragile, and rate-limited by whatever the UI decides today.
* it is **not production code**. It shells out to the cloud-browser CLI, which exists in the
  development sandbox and not in a deployed pipeline. A deployed worker needs an API path.

What it does prove: a real outbound model call, with real generated content, on the user's own
free account, so the pipeline can be exercised end to end without a paid model and without
sending client data anywhere.

Two modes:

    browser_worker.py --prompt-file P --out O [--expect-json] [--lease-id L] [--tab-id T]
    browser_worker.py --run-dir R --stages S [--expect-json] [--lease-id L] [--tab-id T]

The second is the resume path. ``S`` is a JSON list of ``{"name": ..., "prompt": ...}`` entries,
and the run directory keeps one directory per stage: ``prompt.txt``, ``page.txt`` (what the page
actually said, always kept) and ``answer.json`` (only when a usable answer was read). A stage
whose ``answer.json`` parses is skipped on the next run, so a stall costs the stage it happened
on and nothing before it. ``progress.json`` is rewritten after every stage, and the run stops at
the first stage that does not produce a usable answer, naming that stage on stderr.

An answer that is not the requested JSON is a failure, loudly, with the page text kept. It is
never replaced by a stub, a default or a recorded replay: a stage that did not answer has not
answered, and a pipeline that papers over that is a pipeline whose review pack is fiction.

Exit status 0 means every stage produced a usable answer. It does not mean the answers are good;
the caller judges that, which is the same rule every other stage answer is held to.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

CHAT_URL = "https://chatgpt.com/"
ANSWER_MARKER = "ChatGPT said:"
FOOTER = "ChatGPT is AI and can make mistakes"


def call(tools: str, *args: str, stdin: str | None = None, check: bool = True) -> str:
    finished = subprocess.run([tools, *args], capture_output=True, text=True, input=stdin)
    if check and finished.returncode != 0:
        raise SystemExit(f"{tools} {' '.join(args)} failed: "
                         f"{(finished.stderr or finished.stdout)[-800:]}")
    return finished.stdout


def acquire(tools: str, task: str) -> tuple[str, int]:
    result = json.loads(call(tools, "cloud_browser_scheduler", "acquire",
                             "--task-description", task, "--url", CHAT_URL, "--json"))
    return result["lease_id"], int(result["tab_id"])


def page_text(tools: str, lease: str, tab: int) -> str:
    return call(tools, "cloud_browser", "execute-js", "--lease-id", lease, "--tab-id", str(tab),
                "--script", "return document.body.innerText", check=False)


def answer_so_far(text: str) -> str:
    """The assistant's answer, cut out of the page text.

    The marker is the UI's own label; the footer is the notice under the composer. Everything
    between them is the answer as the page renders it.
    """
    start = text.find(ANSWER_MARKER)
    if start < 0:
        return ""
    body = text[start + len(ANSWER_MARKER):]
    end = body.find(FOOTER)
    if end >= 0:
        body = body[:end]
    return body.strip()


def first_json_value(text: str) -> str:
    """The first balanced JSON object in the text, so UI chrome after it cannot spoil the parse.

    Defect, found and fixed: the web UI appends a control of its own *inside* the answer's
    container ("Do you like this personality?"). A strict json.loads on the whole block then
    fails on a complete answer, and a driver that treated that as "no answer" would retry a stage
    that had in fact succeeded. The mechanism is that the container's innerText is not the
    answer's text; the object is cut out by counting braces, string-aware, and returned unchanged.
    """
    start = text.find("{")
    if start < 0:
        return text
    depth, in_string, escaped = 0, False, False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start:index + 1]
    return text


def send(tools: str, lease: str, tab: int, prompt: str) -> None:
    page = call(tools, "cloud_browser", "read-page", "--lease-id", lease, "--tab-id", str(tab))
    box = re.search(r'textbox "Ask ChatGPT"[^\n]*\[ref=(n\d+)\]', page)
    if box is None:
        raise SystemExit("no composer on the page; the UI changed or the session is not signed in")
    call(tools, "cloud_browser", "form-input", "--lease-id", lease, "--ref", box.group(1),
         "--value-stdin", stdin=prompt)
    page = call(tools, "cloud_browser", "read-page", "--lease-id", lease, "--tab-id", str(tab))
    button = re.search(r'button "Send" \[ref=(n\d+)\]', page)
    if button is None:
        raise SystemExit("no Send control after filling the composer")
    call(tools, "cloud_browser", "click", "--lease-id", lease, "--ref", button.group(1))


def wait_for_answer(tools: str, lease: str, tab: int, timeout: float,
                    expect_json: bool) -> dict:
    """Poll until the answer stops changing, and parses if JSON was asked for."""
    deadline = time.monotonic() + timeout
    last, stable, polls, page = "", 0, 0, ""
    while time.monotonic() < deadline:
        polls += 1
        page = page_text(tools, lease, tab)
        text = answer_so_far(page)
        if text and text == last:
            stable += 1
        else:
            stable = 0
        last = text
        if text and stable >= 2:
            if not expect_json:
                return {"text": text, "complete": True, "polls": polls, "page_text": page}
            candidate = first_json_value(text)
            try:
                json.loads(candidate)
            except json.JSONDecodeError:
                continue
            return {"text": candidate, "complete": True, "polls": polls, "page_text": page}
    return {"text": last, "complete": False, "polls": polls, "page_text": page}


def one_call(tools: str, prompt: str, lease: str, tab: int, timeout: float,
             expect_json: bool) -> dict:
    call(tools, "cloud_browser", "navigate", "--lease-id", lease, "--tab-id", str(tab),
         "--url", CHAT_URL)
    send(tools, lease, tab, prompt)
    return wait_for_answer(tools, lease, tab, timeout, expect_json)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def run_stages(tools: str, run_dir: Path, stages: list[dict], lease: str, tab: int,
               timeout: float, expect_json: bool) -> dict:
    """Run each stage once, skipping the ones a previous run finished. Stop at the first failure."""
    run_dir.mkdir(parents=True, exist_ok=True)
    progress_path = run_dir / "progress.json"
    progress = _read_json(progress_path) or {"stages": {}}
    for stage in stages:
        name = str(stage["name"])
        stage_dir = run_dir / name
        stage_dir.mkdir(parents=True, exist_ok=True)
        answer_path = stage_dir / "answer.json"
        if answer_path.exists():
            try:
                json.loads(answer_path.read_text(encoding="utf-8"))
                progress["stages"][name] = {"status": "done", "resumed": True, "at": _now()}
                progress_path.write_text(json.dumps(progress, indent=1), encoding="utf-8")
                print(f"{name:<24} done (already answered, skipped)")
                continue
            except json.JSONDecodeError:
                # a corrupt answer file is not an answer; fall through and ask again
                pass
        prompt = Path(str(stage["prompt"])).read_text(encoding="utf-8")
        (stage_dir / "prompt.txt").write_text(prompt, encoding="utf-8")
        outcome = one_call(tools, prompt, lease, tab, timeout, expect_json)
        # the page is kept whether or not the answer was usable: it is the only record of what the
        # UI actually said, and a stall or a refusal is evidence rather than an absence
        (stage_dir / "page.txt").write_text(outcome.get("page_text", ""), encoding="utf-8")
        if outcome["complete"]:
            answer_path.write_text(outcome["text"] + "\n", encoding="utf-8")
            status = "done"
        elif outcome["text"]:
            status = "not_the_requested_json"
        else:
            status = "stalled"
        progress["stages"][name] = {"status": status, "answer_chars": len(outcome["text"]),
                                    "polls": outcome["polls"], "at": _now()}
        progress_path.write_text(json.dumps(progress, indent=1), encoding="utf-8")
        print(f"{name:<24} {status} ({len(outcome['text'])} chars, {outcome['polls']} polls)")
        if status != "done":
            print(f"stopped at stage {name!r}: {status}. The page text it saw is in "
                  f"{stage_dir / 'page.txt'}; no answer file was written, so a later run retries "
                  f"this stage and skips the ones before it.", file=sys.stderr)
            return progress
    return progress


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tools", default="tools", help="the cloud-browser CLI to drive")
    parser.add_argument("--prompt-file", default=None)
    parser.add_argument("--out", default=None)
    parser.add_argument("--run-dir", default=None)
    parser.add_argument("--stages", default=None)
    parser.add_argument("--lease-id", default=None)
    parser.add_argument("--tab-id", type=int, default=None)
    parser.add_argument("--timeout", type=float, default=240.0)
    parser.add_argument("--expect-json", action="store_true")
    options = parser.parse_args(argv)

    if bool(options.run_dir) != bool(options.stages):
        parser.error("--run-dir and --stages go together")
    if not options.run_dir and not (options.prompt_file and options.out):
        parser.error("either --prompt-file with --out, or --run-dir with --stages")

    lease, tab = (options.lease_id, options.tab_id) if options.lease_id else acquire(
        options.tools, "browser worker: one stage prompt")
    tab = tab or 1

    if options.run_dir:
        stages = json.loads(Path(options.stages).read_text(encoding="utf-8"))
        progress = run_stages(options.tools, Path(options.run_dir), stages, lease, tab,
                              options.timeout, options.expect_json)
        done = [name for name, row in progress["stages"].items() if row["status"] == "done"]
        print(json.dumps({"stages": len(stages), "done": len(done)}))
        return 0 if len(done) == len(stages) else 1

    prompt = Path(options.prompt_file).read_text(encoding="utf-8")
    outcome = one_call(options.tools, prompt, lease, tab, options.timeout, options.expect_json)
    result = {"lease_id": lease, "tab_id": tab, "url": CHAT_URL, "prompt_chars": len(prompt),
              **outcome}
    Path(options.out).write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k not in ("text", "page_text")}))
    print(f"answer chars: {len(result['text'])}")
    return 0 if result["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
