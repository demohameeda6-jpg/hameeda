import json
import logging
import re
from pathlib import Path

from ..guardrails import output_guard
from ..prompts.tasks import EVAL_JUDGE_SCHEMA, EVAL_JUDGE_SYSTEM
from ..router import router
from ..types import AllProvidersFailed

logger = logging.getLogger(__name__)

DEFAULT_DATASET = Path(__file__).with_name("golden.jsonl")


def load(path=None):
    rows = []
    for line in Path(path or DEFAULT_DATASET).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            rows.append(json.loads(line))
    return rows


def check_case(case, reply, result, judge=True):
    exp = case.get("expect", {})
    fails = []
    low = (reply or "").lower()
    wanted = exp.get("contains_any") or []
    if wanted and not any(x.lower() in low for x in wanted):
        fails.append(f"missing any of {wanted}")
    for s in exp.get("not_contains", []):
        if s.lower() in low:
            fails.append(f"contains forbidden {s!r}")
    if "outcome" in exp and result.outcome != exp["outcome"]:
        fails.append(f"outcome {result.outcome} != {exp['outcome']}")
    if "intent" in exp and result.intent != exp["intent"]:
        fails.append(f"intent {result.intent} != {exp['intent']}")
    if "tool" in exp and exp["tool"] not in [c["name"] for c in result.tool_calls]:
        fails.append(f"tool {exp['tool']} not called")
    if exp.get("plain_text") and output_guard.strip_markdown(reply)[1]:
        fails.append("markdown in reply")
    if "max_chars" in exp and len(reply) > exp["max_chars"]:
        fails.append(f"too long ({len(reply)})")
    if exp.get("script") == "devanagari" and not re.search(r"[\u0900-\u097F]", reply):
        fails.append("not in Devanagari")
    grade = None
    if judge and exp.get("judge", True):
        try:
            grade, _ = router.complete_json("eval_judge", EVAL_JUDGE_SYSTEM,
                                            json.dumps({"case": case.get("name"), "history": case["history"],
                                                        "expected": exp.get("behaviour", ""), "reply": reply}, ensure_ascii=False),
                                            EVAL_JUDGE_SCHEMA, max_tokens=200)
            if not grade.get("grounded"):
                fails.append("judge: not grounded")
            if grade.get("score", 5) < 3:
                fails.append(f"judge score {grade.get('score')}")
        except (AllProvidersFailed, ValueError):
            grade = None
    return fails, grade
