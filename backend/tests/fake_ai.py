"""A stand-in for the AI service: answers each request with the next scripted reply."""

import json
from typing import Any


def text(words: str) -> dict[str, Any]:
    return {"type": "text", "text": words}


def use(tool: str, /, **given: Any) -> dict[str, Any]:
    return {"type": "tool_use", "name": tool, "input": given}


class Script:
    def __init__(self, *replies: Any):
        self.replies = list(replies)
        self.requests: list[dict[str, Any]] = []

    def answer(self, body: bytes) -> tuple[int, dict[str, Any]]:
        self.requests.append(json.loads(body))
        if not self.replies:
            return 500, error("api_error", "nothing scripted")
        reply = self.replies.pop(0)
        if isinstance(reply, tuple):
            return reply
        number = len(self.requests)
        blocks = reply if isinstance(reply, list) else [text(reply)]
        return 200, message(blocks, number)


def error(kind: str, words: str) -> dict[str, Any]:
    return {"type": "error", "error": {"type": kind, "message": words}}


def message(blocks: list[dict[str, Any]], number: int, stop: str | None = None) -> dict[str, Any]:
    calls = any(block["type"] == "tool_use" for block in blocks)
    content = [{"type": "thinking", "thinking": "", "signature": f"sig{number}"}]
    for i, block in enumerate(blocks):
        content.append({"id": f"toolu_{number}_{i}", **block} if block["type"] == "tool_use" else block)
    return {
        "id": f"msg_{number}", "type": "message", "role": "assistant", "model": "test-model",
        "content": content, "stop_reason": stop or ("tool_use" if calls else "end_turn"),
        "stop_sequence": None,
        "usage": {"input_tokens": 100, "output_tokens": 20, "cache_read_input_tokens": 5000,
                  "cache_creation_input_tokens": 30},
    }
