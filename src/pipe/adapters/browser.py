"""A browser-driven worker as an adapter: the answer comes from a chat session, not an API.

This adapter exists because this project has no API key and an API key bills per token. What it
does is hand one built prompt to the browser worker, take the answer back, and return the same
``Response`` every other adapter returns. What it does not do is pretend to be an API adapter:

* there is no wire shape, no endpoint and no credential. ``endpoint`` is None and
  ``credential_env`` is None, so nothing here can be mistaken for a provider destination.
* it constructs no transport. The browser worker is not an HTTP call, and a transport is the thing
  that dials a host; a stage served by this adapter must not have one.
* it reports **no usage**. The web UI says nothing about tokens, so ``Usage.status`` is
  ``missing`` rather than zeros that would reconcile against a reservation nobody measured.

The worker command comes from ``PIPE_BROWSER_WORKER`` and nowhere else: no default path, no
fallback command, no implicit "try the browser if the network fails". Unset means the adapter is
dormant, which is a refusal rather than a quieter way to answer.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .base import Adapter, DormantAdapter, MalformedResponse, Request, Response, Usage

WORKER_ENV = "PIPE_BROWSER_WORKER"
WORKER_TIMEOUT_ENV = "PIPE_BROWSER_WORKER_TIMEOUT"


@dataclass
class BrowserAdapter(Adapter):
    """One stage answer, typed into a chat and read back. No transport, no usage numbers."""

    provider_key: str = "browser-chat"
    endpoint: str | None = None
    credential_env: str | None = None

    def prepare(self, request: Request) -> Any:  # pragma: no cover - not a wire adapter
        raise MalformedResponse(
            "the browser worker has no wire request to prepare: it types a prompt into a page "
            "rather than sending bytes to an endpoint")

    def call(self, request: Request) -> Response:
        command = os.environ.get(WORKER_ENV)
        if not command:
            raise DormantAdapter(
                f"the browser worker is not configured: {WORKER_ENV} names no worker command, "
                "so this adapter has nothing to drive")
        prompt = f"{request.system_prompt}\n\n{request.context}"
        timeout = float(os.environ.get(WORKER_TIMEOUT_ENV, "300"))
        with tempfile.TemporaryDirectory(prefix="pipe-browser-") as workdir:
            prompt_path = Path(workdir) / "prompt.txt"
            out_path = Path(workdir) / "result.json"
            prompt_path.write_text(prompt, encoding="utf-8")
            finished = subprocess.run(
                [sys.executable, command, "--prompt-file", str(prompt_path),
                 "--out", str(out_path), "--expect-json"],
                capture_output=True, text=True, timeout=timeout)
            if not out_path.exists():
                raise MalformedResponse(
                    "the browser worker wrote no result: "
                    f"exit {finished.returncode}, "
                    f"{(finished.stderr or finished.stdout)[-500:]}")
            result = json.loads(out_path.read_text(encoding="utf-8"))
        page_text = str(result.get("page_text", ""))
        if not result.get("complete"):
            raise MalformedResponse(
                "the browser worker did not produce the requested answer; the page said: "
                f"{page_text[-500:] or '(nothing)'}")
        text = str(result.get("text", ""))
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as refused:
            raise MalformedResponse(
                f"the browser worker's answer is not JSON: {refused}; the page said: "
                f"{page_text[-500:] or '(nothing)'}") from refused
        if not isinstance(parsed, dict):
            raise MalformedResponse("the browser worker answered with JSON that is not an object")
        return Response(
            text=text,
            parsed=parsed,
            usage=Usage(status="missing"),
            provider_request_id=None,
            context_pack_hash=hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
            raw=page_text,
        )
