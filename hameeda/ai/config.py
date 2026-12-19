from dataclasses import dataclass, field
from functools import lru_cache

from django.conf import settings


@dataclass(frozen=True)
class ModelSpec:
    name: str
    provider: str
    base_url: str
    model_id: str
    locality: str = "local"
    api_key_setting: str = ""
    context_window: int = 32768
    max_output: int = 1024
    supports_tools: bool = True
    supports_json_schema: bool = True
    disable_thinking: bool = False
    cost_in_per_1k: float = 0.0
    cost_out_per_1k: float = 0.0
    timeout_s: float = 45.0
    max_concurrency: int = 64
    extra_body: dict = field(default_factory=dict)
    headers: dict = field(default_factory=dict)

    @property
    def is_local(self):
        return self.locality == "local"


DEFAULT_MODELS = {
    "local-chat": {
        "provider": "vllm",
        "base_url": "http://vllm-chat:8000/v1",
        "model_id": "Qwen/Qwen3-14B-AWQ",
        "context_window": 32768,
        "max_output": 900,
        "disable_thinking": True,
        "timeout_s": 40,
    },
    "local-small": {
        "provider": "vllm",
        "base_url": "http://vllm-small:8000/v1",
        "model_id": "Qwen/Qwen3-4B-AWQ",
        "context_window": 32768,
        "max_output": 600,
        "disable_thinking": True,
        "timeout_s": 20,
    },
    "local-cpu": {
        "provider": "transformers",
        "base_url": "",
        "model_id": "Qwen/Qwen3-0.6B",
        "context_window": 8192,
        "max_output": 400,
        "supports_tools": False,
        "supports_json_schema": False,
        "disable_thinking": True,
        "timeout_s": 60,
        "max_concurrency": 1,
    },
    "local-vision": {
        "provider": "vllm",
        "base_url": "http://vllm-vision:8000/v1",
        "model_id": "Qwen/Qwen2.5-VL-7B-Instruct-AWQ",
        "context_window": 16384,
        "max_output": 400,
        "supports_tools": False,
        "timeout_s": 40,
        "max_concurrency": 16,
    },
    "cloud-fallback": {
        "provider": "openai_compat",
        "locality": "cloud",
        "base_url": "https://openrouter.ai/api/v1",
        "model_id": "openai/gpt-4o-mini",
        "api_key_setting": "OPENROUTER_API_KEY",
        "context_window": 128000,
        "max_output": 900,
        "cost_in_per_1k": 0.00015,
        "cost_out_per_1k": 0.0006,
        "timeout_s": 40,
    },
}

DEFAULT_ROUTES = {
    "reply": ["local-chat", "local-small", "local-cpu", "cloud-fallback"],
    "reply_repair": ["local-chat", "local-small", "cloud-fallback"],
    "extract": ["local-small", "local-chat", "local-cpu", "cloud-fallback"],
    "classify": ["local-small", "local-chat", "cloud-fallback"],
    "summarize": ["local-small", "local-chat", "cloud-fallback"],
    "followup": ["local-small", "local-chat", "local-cpu", "cloud-fallback"],
    "alert_summary": ["local-small", "local-chat", "cloud-fallback"],
    "eval_judge": ["local-chat", "cloud-fallback"],
    "vision": ["local-vision"],
    "fact_check": ["local-small", "local-chat"],
    "nba": ["local-small", "local-chat"],
}


def _lora_model():
    adapter = getattr(settings, "AI_LORA_ADAPTER", "") or ""
    if not adapter:
        return None
    base = DEFAULT_MODELS["local-chat"]
    return {**base, "model_id": adapter, "base_url": getattr(settings, "AI_LORA_BASE_URL", "") or base["base_url"]}


@lru_cache(maxsize=1)
def models() -> dict:
    raw = {**DEFAULT_MODELS}
    ft = _lora_model()
    if ft:
        raw["local-ft"] = ft
    for name, override in (getattr(settings, "AI_MODELS", {}) or {}).items():
        raw[name] = {**raw.get(name, {}), **override}
    out = {}
    for name, cfg in raw.items():
        if cfg.get("enabled") is False:
            continue
        cfg = {k: v for k, v in cfg.items() if k != "enabled"}
        out[name] = ModelSpec(name=name, **cfg)
    return out


@lru_cache(maxsize=1)
def routes() -> dict:
    custom = getattr(settings, "AI_ROUTES", {}) or {}
    merged = {**DEFAULT_ROUTES, **custom}
    if _lora_model():
        for task in getattr(settings, "AI_LORA_TASKS", ("reply", "followup")):
            if task in merged and task not in custom and "local-ft" not in merged[task]:
                merged[task] = ["local-ft"] + list(merged[task])
    available = models()
    return {task: [m for m in chain if m in available] for task, chain in merged.items()}


def spec(name: str) -> ModelSpec:
    return models()[name]


def reset():
    models.cache_clear()
    routes.cache_clear()
