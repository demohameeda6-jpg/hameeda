import abc
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional


@dataclass
class InboundEvent:
    kind: str
    account: Any
    sender: str = ""
    text: str = ""
    external_id: str = ""
    timestamp: datetime | None = None
    profile_name: str = ""
    answerable: bool = True
    media: list = field(default_factory=list)
    reply_to: str = ""
    status: str = ""
    error_code: str = ""
    error_title: str = ""
    recipient: str = ""
    payload: str = ""
    location: dict = field(default_factory=dict)
    raw: dict = field(default_factory=dict)


@dataclass
class SendResult:
    ok: bool
    external_id: str = ""
    error: str = ""
    error_code: str = ""
    retryable: bool = True
    permanent: bool = False
    retry_after_s: float = 0.0


class ChannelAdapter(abc.ABC):
    name = ""
    rate_per_sec = 10.0
    burst = 20
    max_text = 4000

    @abc.abstractmethod
    def account_for(self, outbound):
        raise NotImplementedError

    @abc.abstractmethod
    def send(self, outbound) -> SendResult:
        raise NotImplementedError

    def can_send_freeform(self, conversation, human=False) -> bool:
        return True

    def before_reply(self, conversation, inbound_row):
        pass

    def split(self, text: str):
        if len(text) <= self.max_text:
            return [text]
        parts, cur = [], ""
        for para in text.split("\n\n"):
            if len(cur) + len(para) + 2 > self.max_text and cur:
                parts.append(cur.strip())
                cur = ""
            while len(para) > self.max_text:
                cut = para.rfind(" ", 0, self.max_text)
                cut = cut if cut > self.max_text * 0.6 else self.max_text
                parts.append(para[:cut].strip())
                para = para[cut:]
            cur += para + "\n\n"
        if cur.strip():
            parts.append(cur.strip())
        return parts


def classify_graph_error(status: int, body: dict) -> SendResult:
    err = (body or {}).get("error") or {}
    code = str(err.get("code") or status)
    sub = str(err.get("error_subcode") or "")
    msg = err.get("error_user_msg") or err.get("message") or f"HTTP {status}"
    permanent_codes = {"100", "131026", "131047", "131051", "131052", "131053", "132000", "132001", "133010", "190", "10", "200", "551", "2018278", "2534022"}
    rate_codes = {"4", "17", "32", "613", "80007", "130429", "131048", "131056"}
    if code in rate_codes or status == 429:
        return SendResult(False, error=msg, error_code=code, retryable=True, retry_after_s=60)
    if code in permanent_codes or sub in {"2018001", "2018108", "2534022"} or status in (400, 403, 404):
        return SendResult(False, error=msg, error_code=code, retryable=False, permanent=True)
    return SendResult(False, error=msg, error_code=code, retryable=status >= 500 or status == 0)
