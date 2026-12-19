import os
from dataclasses import dataclass, field


def _b(name, default=False):
    v = os.environ.get(name)
    return default if v in (None, "") else v.strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Settings:
    token: str = os.environ.get("INFERENCE_TOKEN", "")
    device: str = os.environ.get("INFERENCE_DEVICE", "auto")
    fp16: bool = _b("INFERENCE_FP16", True)
    fake: bool = _b("INFERENCE_FAKE", False)
    cache_dir: str = os.environ.get("HF_HOME", "/models")
    embed_model: str = os.environ.get("EMBED_MODEL", "BAAI/bge-m3")
    embed_max_len: int = int(os.environ.get("EMBED_MAX_LEN", "512"))
    rerank_model: str = os.environ.get("RERANK_MODEL", "BAAI/bge-reranker-v2-m3")
    rerank_max_len: int = int(os.environ.get("RERANK_MAX_LEN", "512"))
    langid_model: str = os.environ.get("LANGID_MODEL", "facebook/fasttext-language-identification")
    langid_revision: str = os.environ.get("LANGID_REVISION", "main")
    sentiment_model: str = os.environ.get("SENTIMENT_MODEL", "cardiffnlp/twitter-xlm-roberta-base-sentiment")
    ner_model: str = os.environ.get("NER_MODEL", "Davlan/xlm-roberta-base-ner-hrl")
    heads_dir: str = os.environ.get("HEADS_DIR", "/models/heads")
    asr_model: str = os.environ.get("ASR_MODEL", "large-v3-turbo")
    asr_compute: str = os.environ.get("ASR_COMPUTE_TYPE", "float16")
    asr_max_seconds: int = int(os.environ.get("ASR_MAX_SECONDS", "300"))
    image_model: str = os.environ.get("IMAGE_MODEL", "google/siglip-base-patch16-256-multilingual")
    image_revision: str = os.environ.get("IMAGE_REVISION", "main")
    nli_model: str = os.environ.get("NLI_MODEL", "MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7")
    nli_revision: str = os.environ.get("NLI_REVISION", "main")
    injection_model: str = os.environ.get("INJECTION_MODEL", "protectai/deberta-v3-base-prompt-injection-v2")
    injection_revision: str = os.environ.get("INJECTION_REVISION", "main")
    safety_model: str = os.environ.get("SAFETY_MODEL", "Qwen/Qwen3Guard-Gen-0.6B")
    safety_revision: str = os.environ.get("SAFETY_REVISION", "main")
    allow_no_auth: bool = _b("INFERENCE_ALLOW_NO_AUTH", False)
    max_image_bytes: int = int(os.environ.get("MAX_IMAGE_BYTES", str(8 * 1024 * 1024)))
    max_audio_bytes: int = int(os.environ.get("MAX_AUDIO_BYTES", str(25 * 1024 * 1024)))
    enabled: tuple = field(default_factory=lambda: tuple(
        x.strip() for x in os.environ.get("INFERENCE_ENABLED", "embed,rerank,langid,sentiment,pii,asr,image,nli,guard").split(",") if x.strip()))
    max_batch: int = int(os.environ.get("MAX_BATCH", "64"))
    batch_wait_ms: int = int(os.environ.get("BATCH_WAIT_MS", "8"))
    max_texts: int = int(os.environ.get("MAX_TEXTS_PER_REQUEST", "256"))
    max_chars: int = int(os.environ.get("MAX_CHARS_PER_TEXT", "8000"))
    warmup: bool = _b("WARMUP", True)


settings = Settings()
