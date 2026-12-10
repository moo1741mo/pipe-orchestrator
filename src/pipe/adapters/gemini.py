"""Gemini, through generateContent with a response schema."""
from __future__ import annotations

import json
from dataclasses import dataclass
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
    require_complete,
    require_object,
    usage_from,
)

BASE = "https://generativelanguage.googleapis.com/v1beta/models"


@dataclass
class GeminiAdapter(Adapter):
    provider_key: str = "gemini"
    # The destination this adapter is bound to, declared here rather than left to the request it
    # builds: execution reads this attribute to bind the transport, so an adapter without it is a
    # provider that can never dial. The per-request URL carries the model, and the transport
    # compares origins, so BASE is the binding and prepare() is free to append the model.
    endpoint: str = BASE
    credential_env: str = "GEMINI_API_KEY"

    def prepare(self, request: Request) -> PreparedRequest:
        body: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": request.system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": request.context}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseSchema": request.response_schema,
                "maxOutputTokens": request.max_output_tokens,
                "temperature": request.temperature,
            },
        }
        headers = {"content-type": "application/json", "user-agent": USER_AGENT}
        key = secrets.credential(self.credential_env)
        if key:
            headers["x-goog-api-key"] = key
        return PreparedRequest(f"{BASE}/{request.model_id}:generateContent", headers,
                               json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8"))

    def parse(self, prepared: PreparedRequest, answer: WireAnswer) -> Response:
        if answer.status >= 400:
            raise http_error("gemini", answer)
        raw = answer.raw
        data = require_object(raw, what="gemini response")
        candidates = data.get("candidates")
        if not isinstance(candidates, list) or not candidates:
            raise MalformedResponse("gemini: no candidates in the response")
        first = candidates[0]
        if not isinstance(first, dict):
            raise MalformedResponse("gemini: the candidate is not an object")
        content = first.get("content")
        parts = content.get("parts") if isinstance(content, dict) else None
        if not isinstance(parts, list) or not parts:
            raise MalformedResponse("gemini: the candidate carries no parts")
        text = "".join(part.get("text", "") for part in parts if isinstance(part, dict))
        usage = usage_from(data.get("usageMetadata"), input_key="promptTokenCount",
                           output_key="candidatesTokenCount", total_key="totalTokenCount")
        # parsed before the truncation check on purpose: a cut call still reports what it spent
        require_complete(first.get("finishReason"), what="gemini answer", usage=usage)
        parsed = require_object(text, what="gemini answer") if text.strip() else None
        request_id = data.get("responseId")
        return Response(text=text, parsed=parsed, usage=usage,
                        provider_request_id=request_id if isinstance(request_id, str) else None,
                        context_pack_hash=prepared.context_pack_hash, raw=raw,
                        finish_reason=first.get("finishReason"))
