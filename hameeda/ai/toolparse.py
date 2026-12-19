import json
import re
import uuid

from .types import ToolCall

THINK_RE = re.compile(r"<think>.*?</think>\s*", re.DOTALL | re.IGNORECASE)
THINK_OPEN_RE = re.compile(r"^.*?</think>\s*", re.DOTALL | re.IGNORECASE)
HERMES_RE = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.DOTALL)
QWEN_XML_RE = re.compile(r"<tool_call>\s*<function=([\w.-]+)>(.*?)</function>\s*</tool_call>", re.DOTALL)
XML_PARAM_RE = re.compile(r"<parameter=([\w.-]+)>(.*?)</parameter>", re.DOTALL)
LEGACY_RE = re.compile(r"\[\[\s*(BOOK|RESCHEDULE|CANCEL|UPDATE|HANDOVER)\b(.*?)\]\]", re.DOTALL | re.IGNORECASE)
DANGLING_RE = re.compile(r"(<tool_call>.*$)|(\[\[\s*(?:BOOK|RESCHEDULE|CANCEL|UPDATE|HANDOVER)\b.*$)", re.DOTALL | re.IGNORECASE)

LEGACY_TO_TOOL = {
    "BOOK": "book_visit",
    "RESCHEDULE": "reschedule_visit",
    "CANCEL": "cancel_visit",
    "UPDATE": "update_contact",
    "HANDOVER": "handover_to_agent",
}


def strip_thinking(text: str) -> str:
    if not text:
        return ""
    text = THINK_RE.sub("", text)
    if "</think>" in text:
        text = THINK_OPEN_RE.sub("", text)
    return text


def _new_id():
    return "call_" + uuid.uuid4().hex[:12]


def _loads(raw):
    try:
        return json.loads(raw)
    except ValueError:
        fixed = re.sub(r",\s*([}\]])", r"\1", raw)
        fixed = re.sub(r"(?<!\\)'", '"', fixed) if fixed.count('"') == 0 else fixed
        try:
            return json.loads(fixed)
        except ValueError:
            return None


def _coerce(v: str):
    v = v.strip()
    if v.lower() in ("true", "false"):
        return v.lower() == "true"
    if re.fullmatch(r"-?\d+", v):
        return int(v)
    if re.fullmatch(r"-?\d+\.\d+", v):
        return float(v)
    parsed = _loads(v) if v[:1] in "{[" else None
    return parsed if parsed is not None else v


def parse_tool_calls(content: str, known_tools=None):
    text = strip_thinking(content or "")
    calls = []

    def keep(name, args):
        if known_tools is not None and name not in known_tools:
            return
        calls.append(ToolCall(id=_new_id(), name=name, arguments=args if isinstance(args, dict) else {}))

    def hermes(m):
        obj = _loads(m.group(1))
        if isinstance(obj, dict) and obj.get("name"):
            args = obj.get("arguments") or obj.get("parameters") or {}
            if isinstance(args, str):
                args = _loads(args) or {}
            keep(obj["name"], args)
        return ""

    def qwen_xml(m):
        args = {k: _coerce(v) for k, v in XML_PARAM_RE.findall(m.group(2))}
        keep(m.group(1), args)
        return ""

    def legacy(m):
        kind = m.group(1).upper()
        j = re.search(r"\{.*\}", m.group(2) or "", re.DOTALL)
        args = (_loads(j.group(0)) if j else None) or {}
        keep(LEGACY_TO_TOOL[kind], args)
        return ""

    text = QWEN_XML_RE.sub(qwen_xml, text)
    text = HERMES_RE.sub(hermes, text)
    text = LEGACY_RE.sub(legacy, text)
    text = DANGLING_RE.sub("", text)
    return text.strip(), calls


def parse_native(tool_calls_raw):
    out = []
    for tc in tool_calls_raw or []:
        fn = tc.get("function") or {}
        args = fn.get("arguments")
        if isinstance(args, str):
            args = _loads(args) or {}
        out.append(ToolCall(id=tc.get("id") or _new_id(), name=fn.get("name", ""), arguments=args or {}))
    return [c for c in out if c.name]
