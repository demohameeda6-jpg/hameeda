from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict

    def to_message(self):
        import json
        return {"id": self.id, "type": "function", "function": {"name": self.name, "arguments": json.dumps(self.arguments, ensure_ascii=False)}}


@dataclass
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0

    @property
    def total(self):
        return self.prompt_tokens + self.completion_tokens


@dataclass
class ChatRequest:
    messages: list
    task: str = "reply"
    temperature: float = 0.4
    top_p: float = 0.9
    max_tokens: int = 600
    tools: list | None = None
    tool_choice: Any = None
    json_schema: dict | None = None
    stop: list | None = None
    seed: int | None = None
    timeout_s: float = 45.0
    metadata: dict = field(default_factory=dict)


@dataclass
class ChatResult:
    content: str
    tool_calls: list = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)
    model: str = ""
    provider: str = ""
    finish_reason: str = ""
    latency_ms: float = 0.0
    fallback_chain: list = field(default_factory=list)
    raw: dict | None = None

    def json(self):
        import json
        import re
        text = (self.content or "").strip()
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.DOTALL)
        m = re.search(r"\{.*\}|\[.*\]", text, re.DOTALL)
        if not m:
            raise ValueError("no JSON in model output")
        return json.loads(m.group(0))


class ProviderError(Exception):
    def __init__(self, message, retryable=True, status=None):
        super().__init__(message)
        self.retryable = retryable
        self.status = status


class AllProvidersFailed(Exception):
    def __init__(self, task, errors):
        super().__init__(f"all models failed for task {task}: " + "; ".join(f"{k}: {v}" for k, v in errors))
        self.task = task
        self.errors = errors
