from dataclasses import dataclass, field
from typing import Any, Optional

from django.utils import timezone


class AIReplyError(Exception):
    pass


@dataclass
class TurnContext:
    user: Any
    agent: Any
    platform: str | None
    raw_history: list
    conversation: Any = None
    customer_name: str | None = None
    org: Any = None
    dry_run: bool = False
    started_at: Any = field(default_factory=timezone.now)

    history: list = field(default_factory=list)
    latest: str = ""
    first_reply: bool = True
    intro: str = ""
    country: str = "in"
    currency: str = "INR"
    routing: Any = None

    input_verdict: Any = None
    language: Any = None
    language_label: str = "English"
    multilingual_off: bool = False
    intent: Any = None
    sentiment: float = 0.0

    slots: Any = None
    profile: Any = None
    profile_text: str = ""
    summary: str = ""

    retrieval: Any = None
    shared_lines: list = field(default_factory=list)
    pinned_ids: list = field(default_factory=list)
    context_props: dict = field(default_factory=dict)
    stage: str = "new"
    cross_channel: str = ""
    location_note: str = ""
    consent: Any = None
    opted_out: bool = False
    safety_block: str = ""
    model_guard: dict = field(default_factory=dict)
    card_ids: list = field(default_factory=list)
    catalogue: str = ""
    calculator_block: str = ""
    allowed_urls: set = field(default_factory=set)
    inventory_prices: list = field(default_factory=list)

    messages: list = field(default_factory=list)
    tools: list | None = None
    result: Any = None
    draft: str = ""
    tool_outcomes: list = field(default_factory=list)
    booking_outcomes: list = field(default_factory=list)
    handover_tags: list = field(default_factory=list)
    shared_ids: list = field(default_factory=list)

    reply: str = ""
    outcome: str = ""
    short_circuit: bool = False
    skip_reply: bool = False
    guard_events: list = field(default_factory=list)
    timings: dict = field(default_factory=dict)
    handovers_opened: list = field(default_factory=list)
    models_used: list = field(default_factory=list)

    @property
    def conversation_id(self):
        return getattr(self.conversation, "pk", None)

    def event(self, kind: str, detail=None):
        self.guard_events.append({"kind": kind, "detail": detail})


@dataclass
class ReplyResult:
    text: str
    outcome: str
    intent: str = ""
    language: str = ""
    handovers: list = field(default_factory=list)
    retrieved_ids: list = field(default_factory=list)
    tool_calls: list = field(default_factory=list)
    timings: dict = field(default_factory=dict)
    models: list = field(default_factory=list)
    skip: bool = False
    card_ids: list = field(default_factory=list)
    stage: str = ""
