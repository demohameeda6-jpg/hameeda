import logging
import threading
import time

from ..toolparse import parse_tool_calls, strip_thinking
from ..types import ChatRequest, ChatResult, ProviderError, Usage
from .base import Provider

logger = logging.getLogger(__name__)

_LOAD_LOCK = threading.Lock()
_LOADED = {}


def _load(model_id: str):
    with _LOAD_LOCK:
        if model_id in _LOADED:
            return _LOADED[model_id]
        try:
            import torch
            from transformers import AutoModelForCausalLM, AutoTokenizer
        except ImportError as exc:
            raise ProviderError("transformers/torch not installed", retryable=False) from exc
        device = "cuda" if torch.cuda.is_available() else "cpu"
        dtype = torch.float16 if device == "cuda" else torch.float32
        from django.conf import settings
        revision = getattr(settings, "LOCAL_CPU_REVISION", "main")
        tok = AutoTokenizer.from_pretrained(model_id, revision=revision)
        model = AutoModelForCausalLM.from_pretrained(model_id, torch_dtype=dtype, revision=revision).to(device)
        model.eval()
        _LOADED[model_id] = (tok, model, device)
        logger.info("loaded local model %s on %s", model_id, device)
        return _LOADED[model_id]


class TransformersProvider(Provider):
    kind = "transformers"

    def chat(self, req: ChatRequest) -> ChatResult:
        import torch
        tok, model, device = _load(self.spec.model_id)
        started = time.perf_counter()
        kwargs = {"add_generation_prompt": True, "tokenize": False}
        if self.spec.disable_thinking:
            kwargs["enable_thinking"] = False
        if req.tools:
            kwargs["tools"] = req.tools
        try:
            prompt = tok.apply_chat_template(req.messages, **kwargs)
        except TypeError:
            kwargs.pop("enable_thinking", None)
            kwargs.pop("tools", None)
            prompt = tok.apply_chat_template(req.messages, **kwargs)
        inputs = tok(prompt, return_tensors="pt", truncation=True, max_length=self.spec.context_window - req.max_tokens).to(device)
        with torch.inference_mode():
            out = model.generate(
                **inputs,
                max_new_tokens=min(req.max_tokens, self.spec.max_output),
                do_sample=req.temperature > 0,
                temperature=max(req.temperature, 1e-3),
                top_p=req.top_p,
                pad_token_id=tok.eos_token_id,
            )
        gen = out[0][inputs["input_ids"].shape[1]:]
        text = strip_thinking(tok.decode(gen, skip_special_tokens=True))
        calls = []
        if req.tools:
            text, calls = parse_tool_calls(text, {t["function"]["name"] for t in req.tools})
        return ChatResult(
            content=text, tool_calls=calls,
            usage=Usage(int(inputs["input_ids"].shape[1]), int(gen.shape[0])),
            model=self.spec.model_id, provider=self.spec.name, finish_reason="stop",
            latency_ms=round((time.perf_counter() - started) * 1000, 1),
        )

    def health(self):
        try:
            import transformers
            return {"model": self.spec.name, "ok": True, "loaded": self.spec.model_id in _LOADED}
        except ImportError:
            return {"model": self.spec.name, "ok": False, "error": "transformers not installed"}
