import hashlib
import logging
import re
import time

import numpy as np
from django.conf import settings

from hameeda.core.http import ResilientClient, UpstreamError
from hameeda.core.observability import metrics
from hameeda.core.redis_client import get_redis

_log = logging.getLogger(__name__)

logger = logging.getLogger(__name__)

FALLBACK_DIM = 384
EMB_CACHE_TTL = 7 * 86400


def _norm(mat: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(mat, axis=1, keepdims=True)
    n[n == 0] = 1.0
    return (mat / n).astype(np.float32)


class HashingEmbedder:
    name = "hashing-ngram-384"

    def encode(self, texts):
        out = np.zeros((len(texts), FALLBACK_DIM), dtype=np.float32)
        for i, t in enumerate(texts):
            t = f" {(t or '').lower()} "
            words = re.split(r"\s+", t.strip())
            grams = [t[j:j + 3] for j in range(max(0, len(t) - 2))] + words
            for g in grams:
                h = int(hashlib.md5(g.encode("utf-8"), usedforsecurity=False).hexdigest()[:8], 16)
                out[i, h % FALLBACK_DIM] += 1.0 if (h >> 31) & 1 else -1.0
        return _norm(out)


class InferenceClient:
    def __init__(self):
        self._client = None
        self.fallback = HashingEmbedder()

    @property
    def enabled(self):
        return bool(getattr(settings, "INFERENCE_URL", ""))

    @property
    def client(self):
        if self._client is None:
            headers = {}
            token = getattr(settings, "INFERENCE_TOKEN", "")
            if token:
                headers["Authorization"] = f"Bearer {token}"
            self._client = ResilientClient("inference", settings.INFERENCE_URL, timeout=(2, 15), max_retries=2,
                                           allow_internal=True, breaker_threshold=6, breaker_cooldown=15,
                                           default_headers=headers)
        return self._client

    @property
    def embed_model(self):
        return getattr(settings, "EMBED_MODEL", "BAAI/bge-m3") if self.enabled else self.fallback.name

    def _post(self, op, payload):
        started = time.perf_counter()
        try:
            return self.client.json("POST", f"v1/{op}", json=payload, idempotent=True)
        finally:
            metrics.inference_seconds.labels(op).observe(time.perf_counter() - started)

    def _cache_key(self, text, mode):
        return "emb:" + hashlib.sha256(f"{self.embed_model}|{mode}|{text}".encode()).hexdigest()

    def embed(self, texts, mode: str = "passage"):
        texts = [t or "" for t in texts]
        if not texts:
            return np.zeros((0, FALLBACK_DIM), dtype=np.float32), self.embed_model
        if not self.enabled:
            return self.fallback.encode(texts), self.fallback.name
        r = None
        cached = [None] * len(texts)
        try:
            r = get_redis()
            vals = r.mget([self._cache_key(t, mode) for t in texts])
            for i, v in enumerate(vals):
                if v:
                    cached[i] = np.frombuffer(v, dtype=np.float16).astype(np.float32)
        except Exception:
            _log.debug("suppressed %s", "error", exc_info=True)
            r = None
        missing = [i for i, v in enumerate(cached) if v is None]
        if missing:
            try:
                data = self._post("embed", {"texts": [texts[i] for i in missing], "mode": mode})
                vecs = np.asarray(data["vectors"], dtype=np.float32)
            except (UpstreamError, KeyError, ValueError) as exc:
                logger.warning("embedding service unavailable, using hashing fallback: %s", exc)
                return self.fallback.encode(texts), self.fallback.name
            pipe = r.pipeline() if r is not None else None
            for j, i in enumerate(missing):
                cached[i] = vecs[j]
                if pipe is not None:
                    pipe.set(self._cache_key(texts[i], mode), vecs[j].astype(np.float16).tobytes(), ex=EMB_CACHE_TTL)
            if pipe is not None:
                try:
                    pipe.execute()
                except Exception:
                    _log.debug("suppressed %s", "error", exc_info=True)
                    pass
        return _norm(np.vstack(cached)), self.embed_model

    def rerank(self, query: str, docs):
        if not docs:
            return []
        if self.enabled:
            try:
                data = self._post("rerank", {"query": query, "documents": list(docs)})
                return [float(s) for s in data["scores"]]
            except (UpstreamError, KeyError, ValueError) as exc:
                logger.warning("reranker unavailable, using embedding similarity: %s", exc)
        q, _ = self.embed([query], "query")
        d, _ = self.embed(list(docs), "passage")
        return (d @ q[0]).tolist()

    def langid(self, texts):
        if self.enabled:
            try:
                data = self._post("langid", {"texts": list(texts)})
                return [(p["lang"], float(p["score"])) for p in data["predictions"]]
            except (UpstreamError, KeyError, ValueError) as exc:
                logger.info("langid service unavailable: %s", exc)
        return None

    def sentiment(self, texts):
        if self.enabled:
            try:
                data = self._post("sentiment", {"texts": list(texts)})
                return [float(s) for s in data["scores"]]
            except (UpstreamError, KeyError, ValueError) as exc:
                logger.info("sentiment service unavailable: %s", exc)
        return None

    def pii(self, text: str):
        if self.enabled:
            try:
                data = self._post("pii", {"text": text})
                return data.get("entities", [])
            except (UpstreamError, KeyError, ValueError):
                pass
        return None

    def classify(self, head: str, texts):
        if self.enabled:
            try:
                data = self._post("classify", {"head": head, "texts": list(texts)})
                return data["predictions"]
            except (UpstreamError, KeyError, ValueError):
                pass
        return None

    def transcribe(self, audio: bytes, language=None, prompt=None):
        if not self.enabled:
            return None
        import base64
        payload = {"audio_b64": base64.b64encode(audio).decode()}
        if language:
            payload["language"] = language
        if prompt:
            payload["prompt"] = prompt[:500]
        try:
            return self.client.json("POST", "v1/transcribe", json=payload, idempotent=True, timeout=(2, 120))
        except (UpstreamError, ValueError) as exc:
            logger.warning("transcription unavailable: %s", exc)
            return None

    def image_embed(self, images):
        if not self.enabled or not images:
            return None, None
        import base64
        try:
            data = self.client.json("POST", "v1/image-embed", json={"images_b64": [base64.b64encode(i).decode() for i in images]},
                                    idempotent=True, timeout=(2, 60))
            return _norm(np.asarray(data["vectors"], dtype=np.float32)), data.get("model", "")
        except (UpstreamError, KeyError, ValueError) as exc:
            logger.warning("image embedding unavailable: %s", exc)
            return None, None

    def image_text_embed(self, texts):
        if not self.enabled or not texts:
            return None
        try:
            data = self.client.json("POST", "v1/image-text-embed", json={"texts": list(texts)}, idempotent=True)
            return _norm(np.asarray(data["vectors"], dtype=np.float32))
        except (UpstreamError, KeyError, ValueError):
            return None

    def nli(self, pairs):
        if not self.enabled or not pairs:
            return None
        try:
            data = self._post("nli", {"pairs": [[p[:4000], h[:1000]] for p, h in pairs][:64]})
            return data["scores"]
        except (UpstreamError, KeyError, ValueError) as exc:
            logger.info("nli unavailable: %s", exc)
            return None

    def guard(self, text, response=None, checks=("injection", "safety")):
        if not self.enabled or not text:
            return None
        payload = {"text": text[:12000], "checks": list(checks)}
        if response is not None:
            payload["response"] = response[:12000]
        try:
            return self._post("guard", payload)
        except (UpstreamError, KeyError, ValueError) as exc:
            logger.info("guard model unavailable: %s", exc)
            return None

    def health(self):
        if not self.enabled:
            return {"enabled": False, "fallback": self.fallback.name}
        data = self.client.json("GET", "healthz", retry=False, timeout=(1, 3))
        return {"enabled": True, **data}


inference = InferenceClient()
