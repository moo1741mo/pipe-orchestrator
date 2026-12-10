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

Usage:
    browser_worker.py --prompt-file P --out O [--lease-id L] [--tab-id T]
                      [--timeout 240] [--expect-json]

Exit status 0 means an answer was read and written. It does not mean the answer is good; the
caller judges that, which is the same rule every other stage answer is held to.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

TOOLS = "tools"
CHAT_URL = "https://chatgpt.com/"
ANSWER_MARKER = "ChatGPT said:"
FOOTER = "ChatGPT is AI and can make mistakes"


def call(*args: str, stdin: str | None = None, check: bool = True) -> str:
    finished = subprocess.run([TOOLS, *args], capture_output=True, text=True, input=stdin)
    if check and finished.returncode != 0:
        raise SystemExit(f"tools {' '.join(args)} failed: "
                         f"{(finished.stderr or finished.stdout)[-800:]}")
    return finished.stdout


def acquire(task: str) -> tuple[str, int]:
    result = json.loads(call("cloud_browser_scheduler", "acquire",
                             "--task-description", task, "--url", CHAT_URL, "--json"))
    return result["lease_id"], int(result["tab_id"])


def page_text(lease: str, tab: int) -> str:
    return call("cloud_browser", "execute-js", "--lease-id", lease, "--tab-id", str(tab),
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


def send(lease: str, tab: int, prompt: str) -> None:
    page = call("cloud_browser", "read-page", "--lease-id", lease, "--tab-id", str(tab))
    box = re.search(r'textbox "Ask ChatGPT"[^\n]*\[ref=(n\d+)\]', page)
    if box is None:
        raise SystemExit("no composer on the page; the UI changed or the session is not signed in")
    call("cloud_browser", "form-input", "--lease-id", lease, "--ref", box.group(1),
         "--value-stdin", stdin=prompt)
    page = call("cloud_browser", "read-page", "--lease-id", lease, "--tab-id", str(tab))
    button = re.search(r'button "Send" \[ref=(n\d+)\]', page)
    if button is None:
        raise SystemExit("no Send control after filling the composer")
    call("cloud_browser", "click", "--lease-id", lease, "--ref", button.group(1))


def first_json_value(text: str) -> str:
    """The first balanced JSON object in the text, so UI chrome after it cannot spoil the parse.

    The web UI sometimes appends a control of its own inside the answer's container ("Do you like
    this personality?"), and a strict json.loads on the whole block then fails on a complete
    answer. This cuts the object out by counting braces, string-aware, and returns it unchanged.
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


def wait_for_answer(lease: str, tab: int, timeout: float, expect_json: bool) -> dict:
    """Poll until the answer stops changing, and parses if JSON was asked for."""
    deadline = time.monotonic() + timeout
    last, stable, polls = "", 0, 0
    while time.monotonic() < deadline:
        polls += 1
        text = answer_so_far(page_text(lease, tab))
        if text and text == last:
            stable += 1
        else:
            stable = 0
        last = text
        if text and stable >= 2:
            if not expect_json:
                return {"text": text, "complete": True, "polls": polls}
            try:
                json.loads(first_json_value(text))
                return {"text": first_json_value(text), "complete": True, "polls": polls}
            except json.JSONDecodeError:
                pass
        time.sleep(5)
    return {"text": last, "complete": False, "polls": polls}


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--prompt-file", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--lease-id", default=None)
    parser.add_argument("--tab-id", type=int, default=None)
    parser.add_argument("--timeout", type=float, default=240.0)
    parser.add_argument("--expect-json", action="store_true")
    options = parser.parse_args(argv)

    prompt = Path(options.prompt_file).read_text(encoding="utf-8")
    lease, tab = (options.lease_id, options.tab_id) if options.lease_id else acquire(
        "browser worker: one stage prompt")
    if tab is None:
        tab = 1
    call("cloud_browser", "navigate", "--lease-id", lease, "--tab-id", str(tab), "--url", CHAT_URL)
    send(lease, tab, prompt)
    outcome = wait_for_answer(lease, tab, options.timeout, options.expect_json)
    result = {"lease_id": lease, "tab_id": tab, "url": CHAT_URL,
              "prompt_chars": len(prompt), **outcome}
    Path(options.out).write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "text"}))
    print(f"answer chars: {len(result['text'])}")
    return 0 if result["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
