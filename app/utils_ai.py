import logging

from hameeda.ai.pipeline.context import AIReplyError
from hameeda.ai.prompts.persona import (
    CHANNEL_STYLE,
    DEFAULT_SIGNATURE,
    PLACEHOLDER_NAMES,
    SIGNATURE_PLATFORMS,
    TONE_GUIDE,
    assistant_name,
    corrections_block,
    effective_signature,
    intro_line,
)
from hameeda.ai.prompts.persona import clean_history as _clean_history
from hameeda.ai.prompts.persona import finalize as _finalize
from hameeda.ai.prompts.persona import real_name as _real_name
from hameeda.ai.prompts.persona import with_intro as _with_intro

from .text_clean import (
    plain_text,
    strip_old_signature,
    strip_quoted_reply,
)

logger = logging.getLogger(__name__)

__all__ = [
    "CHANNEL_STYLE",
    "DEFAULT_SIGNATURE",
    "PLACEHOLDER_NAMES",
    "SIGNATURE_PLATFORMS",
    "TONE_GUIDE",
    "AIReplyError",
    "_call_model",
    "_clean_history",
    "_finalize",
    "_real_name",
    "_with_intro",
    "assistant_name",
    "corrections_prompt",
    "effective_signature",
    "generate_ai_reply",
    "intro_line",
    "plain_text",
    "strip_old_signature",
    "strip_quoted_reply",
]


def corrections_prompt(user):
    block = corrections_block(user)
    return block + "\n" if block else ""


def _call_model(messages, task="alert_summary", max_tokens=300, temperature=0.2):
    from hameeda.ai.router import router
    from hameeda.ai.types import AllProvidersFailed, ChatRequest
    try:
        result = router.chat(ChatRequest(messages=messages, task=task, max_tokens=max_tokens, temperature=temperature))
    except AllProvidersFailed as exc:
        raise AIReplyError(str(exc)) from exc
    return result.content or ""


def generate_ai_reply(conversation_history, user, platform=None, customer_name=None, agent=None, conversation=None):
    from hameeda.ai.service import generate
    result = generate(conversation_history, user, platform=platform, customer_name=customer_name, agent=agent,
                      conversation=conversation, dry_run=conversation is None)
    if result.skip or not result.text:
        raise AIReplyError(f"no reply ({result.outcome})")
    return result.text
