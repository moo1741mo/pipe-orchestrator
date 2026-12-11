"""A call whose content is empty still spent tokens, and the attempt must record them.

On the free route the model reasons inside the same completion budget as its answer. A stage-sized
ask that leaves no room returns a choice with no content at all, which the adapter refuses as
malformed. The first version of that path parsed usage only after the content check, so both failed
attempts recorded zero tokens while the provider had billed them, which is how a 50-a-day budget
gets spent blind.
"""

from __future__ import annotations

import json

import pytest

from pipe.adapters.base import MalformedResponse
from pipe.adapters.openai_shape import OpenAICompatible


class _Answer:
    def __init__(self, payload: dict) -> None:
        self.status = 200
        self.raw = json.dumps(payload).encode()
        self.headers: dict[str, str] = {}


def _adapter() -> OpenAICompatible:
    return OpenAICompatible(provider_key="probe", endpoint="https://example.invalid/v1/chat/completions")


def test_empty_content_carries_the_usage_the_provider_reported() -> None:
    payload = {
        "choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": None}}],
        "usage": {"prompt_tokens": 1035, "completion_tokens": 2048, "total_tokens": 3083,
                  "completion_tokens_details": {"reasoning_tokens": 2048}},
    }
    with pytest.raises(MalformedResponse) as refused:
        _adapter().parse(None, _Answer(payload))

    usage = refused.value.usage
    assert usage is not None, "the usage was dropped with the body"
    assert usage.input_tokens == 1035
    assert usage.output_tokens == 2048
    assert usage.reasoning_tokens == 2048
    assert "no message content" in str(refused.value)
