"""OpenRouter, through its chat-completions endpoint."""
from __future__ import annotations

from dataclasses import dataclass, field

from .openai_shape import OpenAICompatible


@dataclass
class OpenRouterAdapter(OpenAICompatible):
    provider_key: str = "openrouter"
    endpoint: str = "https://openrouter.ai/api/v1/chat/completions"
    credential_env: str = "OPENROUTER_API_KEY"
    extra_headers: dict[str, str] | None = field(
        default_factory=lambda: {"http-referer": "https://localhost.invalid/pipeline",
                                 "x-title": "pipe-orchestrator"})
