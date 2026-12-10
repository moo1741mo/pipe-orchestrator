"""The chat-completions shape two of the three providers share.

Groq and OpenRouter both speak it, so the request and response handling live here once and
each provider module only supplies its URL, its headers and its credential variable.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, replace
from typing import Any

from .. import secrets
from .base import (
    USER_AGENT,
    Adapter,
    MalformedResponse,
    PreparedRequest,
    Request,
    Response,
    WireAnswer,
    http_error,
    reasoning_tokens_from,
    require_complete,
    require_object,
    usage_from,
)


@dataclass
class OpenAICompatible(Adapter):
    endpoint: str = ""
    credential_env: str = ""
    extra_headers: dict[str, str] | None = None

    def credential(self) -> str | None:
        return secrets.credential(self.credential_env) if self.credential_env else None

    def prepare(self, request: Request) -> PreparedRequest:
        body: dict[str, Any] = {
            "model": request.model_id,
            "messages": [
                {"role": "system", "content": request.system_prompt},
                {"role": "user", "content": request.context},
            ],
            "temperature": request.temperature,
            "max_completion_tokens": request.max_output_tokens,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": request.schema_name, "schema": request.response_schema,
                                "strict": True},
            },
        }
        if request.reasoning_effort:
            # R9-10: how hard the model thinks is a stage decision, and it is paid for out of the
            # same completion budget as the answer.
            body["reasoning_effort"] = request.reasoning_effort
        headers = {"content-type": "application/json",
                   # Cloudflare in front of api.groq.com answers HTTP 403 "error code: 1010" to
                   # any request carrying Python's default User-Agent, so the wire names itself.
                   "user-agent": USER_AGENT,
                   **(self.extra_headers or {})}
        key = self.credential()
        if key:
            headers["authorization"] = f"Bearer {key}"
        return PreparedRequest(self.endpoint, headers,
                               json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8"))

    def parse(self, prepared: PreparedRequest, answer: WireAnswer) -> Response:
        if answer.status >= 400:
            raise http_error(self.provider_key, answer)
        raw = answer.raw
        data = require_object(raw, what=f"{self.provider_key} response")
        # The usage is parsed before anything can refuse the body. A call whose content is empty
        # still spent tokens, and a stage that fails to parse must record what it spent: on a
        # 50-a-day free budget, attempts that report zero usage spend the day blind.
        usage_block = data.get("usage")
        usage = usage_from(usage_block, input_key="prompt_tokens",
                           output_key="completion_tokens", total_key="total_tokens")
        # R9-11: a reasoning model bills its thinking inside completion_tokens, so the only way to
        # learn what that thinking costs is to read the detail the provider puts beside the count.
        thinking = reasoning_tokens_from(usage_block, details_key="completion_tokens_details",
                                        reasoning_key="reasoning_tokens")
        if thinking is not None and usage.status == usage.VALID:
            usage = replace(usage, reasoning_tokens=thinking)
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            raise MalformedResponse(f"{self.provider_key}: no choices in the response", usage=usage)
        first = choices[0]
        if not isinstance(first, dict):
            raise MalformedResponse(f"{self.provider_key}: the choice is not an object", usage=usage)
        message = first.get("message")
        if not isinstance(message, dict) or not isinstance(message.get("content"), str):
            raise MalformedResponse(f"{self.provider_key}: the choice carries no message content",
                                    usage=usage)
        text = message["content"]
        # parsed before the truncation check on purpose: a cut call still reports what it spent
        require_complete(first.get("finish_reason"), what=f"{self.provider_key} answer",
                         usage=usage)
        parsed = require_object(text, what=f"{self.provider_key} answer") if text.strip() else None
        return Response(text=text, parsed=parsed, usage=usage,
                        provider_request_id=data.get("id") if isinstance(data.get("id"), str) else None,
                        context_pack_hash=prepared.context_pack_hash, raw=raw,
                        finish_reason=first.get("finish_reason"))
