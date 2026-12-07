"""Groq, through its chat-completions endpoint."""
from __future__ import annotations

from dataclasses import dataclass

from .openai_shape import OpenAICompatible


@dataclass
class GroqAdapter(OpenAICompatible):
    provider_key: str = "groq"
    endpoint: str = "https://api.groq.com/openai/v1/chat/completions"
    credential_env: str = "GROQ_API_KEY"
