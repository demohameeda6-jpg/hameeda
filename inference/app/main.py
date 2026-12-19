import asyncio
import base64
import binascii
import hmac
import io
import logging
import os
import tempfile
import time
from contextlib import asynccontextmanager
from typing import List, Literal

import numpy as np
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field, field_validator

from .batching import MicroBatcher
from .config import settings
from .models import registry

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [%(name)s] %(message)s")
logger = logging.getLogger("inference")

STATS = {"requests": 0, "errors": 0, "latency_ms": {}}


def _embed_batch(items):
    by_mode = {}
    for idx, (text, mode) in enumerate(items):
        by_mode.setdefault(mode, []).append((idx, text))
    out = [None] * len(items)
    for mode, rows in by_mode.items():
        vecs = registry.embedder().encode([t for _, t in rows], mode)
        for (idx, _), v in zip(rows, vecs):
            out[idx] = v
    return out


def _rerank_batch(pairs):
    return registry.reranker().score(pairs)


embed_batcher = MicroBatcher(_embed_batch, settings.max_batch, settings.batch_wait_ms, "embed")
rerank_batcher = MicroBatcher(_rerank_batch, settings.max_batch, settings.batch_wait_ms, "rerank")


@asynccontextmanager
async def lifespan(app):
    if settings.warmup:
        loop = asyncio.get_event_loop()
        for name in settings.enabled:
            loader = registry.LOADERS.get(name)
            if loader:
                try:
                    await loop.run_in_executor(None, loader)
                except Exception:
                    logger.exception("warmup of %s failed", name)
    yield


app = FastAPI(title="Hameeda Inference", version="1.0", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


def auth(authorization: str = Header(default="")):
    if not settings.token:
        if settings.allow_no_auth or settings.fake:
            return
        raise HTTPException(status_code=503, detail="INFERENCE_TOKEN is not configured; refusing requests")
    if not hmac.compare_digest(authorization.encode(), f"Bearer {settings.token}".encode()):
        raise HTTPException(status_code=401, detail="unauthorized")


def enabled(name):
    def dep():
        if name not in settings.enabled:
            raise HTTPException(status_code=404, detail=f"{name} disabled")
    return dep


@app.middleware("http")
async def _timing(request: Request, call_next):
    started = time.perf_counter()
    if int(request.headers.get("content-length") or 0) > 4 * 1024 * 1024:
        return JSONResponse({"detail": "payload too large"}, status_code=413)
    STATS["requests"] += 1
    try:
        resp = await call_next(request)
    except Exception:
        STATS["errors"] += 1
        logger.exception("unhandled error on %s", request.url.path)
        return JSONResponse({"detail": "internal error"}, status_code=500)
    ms = round((time.perf_counter() - started) * 1000, 2)
    STATS["latency_ms"][request.url.path] = ms
    resp.headers["X-Elapsed-Ms"] = str(ms)
    return resp


class Texts(BaseModel):
    texts: list[str] = Field(min_length=1)

    @field_validator("texts")
    @classmethod
    def _limits(cls, v):
        if len(v) > settings.max_texts:
            raise ValueError(f"at most {settings.max_texts} texts")
        return [t[: settings.max_chars] for t in v]


class EmbedIn(Texts):
    mode: Literal["query", "passage"] = "passage"


class RerankIn(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    documents: list[str] = Field(min_length=1, max_length=256)


class TextIn(BaseModel):
    text: str = Field(min_length=1, max_length=20000)


class AudioIn(BaseModel):
    audio_b64: str = Field(min_length=8)
    language: str | None = Field(default=None, max_length=8)
    prompt: str | None = Field(default=None, max_length=500)


class ImagesIn(BaseModel):
    images_b64: list[str] = Field(min_length=1, max_length=16)


class ImageTextIn(Texts):
    pass


AUDIO_MAGIC = (b"OggS", b"ID3", b"\xff\xfb", b"\xff\xf3", b"\xff\xf2", b"RIFF", b"fLaC", b"\x1aE\xdf\xa3", b"TEXT")
IMAGE_MAGIC = (b"\xff\xd8\xff", b"\x89PNG", b"RIFF", b"GIF8")


def _decode(b64, limit, magics, kind):
    try:
        raw = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(status_code=422, detail=f"invalid base64 {kind}")
    if len(raw) > limit:
        raise HTTPException(status_code=413, detail=f"{kind} too large")
    if not raw.startswith(magics) and not raw[4:8] == b"ftyp":
        raise HTTPException(status_code=415, detail=f"unsupported {kind} type")
    return raw


class NLIIn(BaseModel):
    pairs: list[list[str]] = Field(min_length=1, max_length=64)

    @field_validator("pairs")
    @classmethod
    def _pairs(cls, v):
        out = []
        for p in v:
            if len(p) != 2:
                raise ValueError("each pair is [premise, hypothesis]")
            out.append([p[0][:4000], p[1][:1000]])
        return out


class GuardIn(BaseModel):
    text: str = Field(min_length=1, max_length=12000)
    response: str | None = Field(default=None, max_length=12000)
    checks: list[Literal["injection", "safety"]] = Field(default_factory=lambda: ["injection", "safety"])


class ClassifyIn(Texts):
    head: str = Field(min_length=1, max_length=40)


@app.get("/healthz")
async def healthz():
    return {"status": "ok", "device": registry.device(), "loaded": registry.loaded(), "fake": settings.fake,
            "enabled": list(settings.enabled), "embed_model": settings.embed_model}


@app.get("/metrics", response_class=PlainTextResponse, dependencies=[Depends(auth)])
async def metrics():
    lines = [f"inference_requests_total {STATS['requests']}", f"inference_errors_total {STATS['errors']}",
             f"inference_embed_batches_total {embed_batcher.batches}", f"inference_embed_items_total {embed_batcher.items}",
             f"inference_rerank_batches_total {rerank_batcher.batches}"]
    for path, ms in STATS["latency_ms"].items():
        lines.append(f'inference_last_latency_ms{{path="{path}"}} {ms}')
    return "\n".join(lines) + "\n"


@app.post("/v1/embed", dependencies=[Depends(auth), Depends(enabled("embed"))])
async def embed(body: EmbedIn):
    vecs = await embed_batcher.submit([(t, body.mode) for t in body.texts])
    arr = np.vstack(vecs).astype(np.float32)
    return {"model": settings.embed_model, "dim": int(arr.shape[1]), "vectors": np.round(arr, 6).tolist()}


@app.post("/v1/rerank", dependencies=[Depends(auth), Depends(enabled("rerank"))])
async def rerank(body: RerankIn):
    scores = await rerank_batcher.submit([(body.query, d[: settings.max_chars]) for d in body.documents])
    return {"model": settings.rerank_model, "scores": [round(float(s), 6) for s in scores]}


@app.post("/v1/langid", dependencies=[Depends(auth), Depends(enabled("langid"))])
async def langid(body: Texts):
    loop = asyncio.get_event_loop()
    preds = await loop.run_in_executor(None, registry.langid().predict, body.texts)
    return {"predictions": preds}


@app.post("/v1/sentiment", dependencies=[Depends(auth), Depends(enabled("sentiment"))])
async def sentiment(body: Texts):
    loop = asyncio.get_event_loop()
    scores = await loop.run_in_executor(None, registry.sentiment().score, body.texts)
    return {"scores": scores}


@app.post("/v1/pii", dependencies=[Depends(auth), Depends(enabled("pii"))])
async def pii(body: TextIn):
    loop = asyncio.get_event_loop()
    ents = await loop.run_in_executor(None, registry.ner().entities, body.text)
    return {"entities": ents}


@app.post("/v1/classify", dependencies=[Depends(auth)])
async def classify(body: ClassifyIn):
    try:
        model = registry.head(body.head)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="unknown head")
    vecs = await embed_batcher.submit([(t, "query") for t in body.texts])
    probs = model.predict_proba(np.vstack(vecs))
    classes = [str(c) for c in model.classes_]
    return {"predictions": [{"label": classes[int(np.argmax(p))], "scores": dict(zip(classes, map(float, p)))} for p in probs]}


@app.post("/v1/transcribe", dependencies=[Depends(auth), Depends(enabled("asr"))])
async def transcribe(body: AudioIn):
    raw = _decode(body.audio_b64, settings.max_audio_bytes, AUDIO_MAGIC, "audio")
    fd, path = tempfile.mkstemp(prefix="asr-", suffix=".bin")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(None, registry.transcriber().transcribe, path, body.language, body.prompt)
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass
    return {"model": settings.asr_model, **result}


def _open_images(items):
    from PIL import Image, ImageOps
    Image.MAX_IMAGE_PIXELS = 40_000_000
    out = []
    for b64 in items:
        raw = _decode(b64, settings.max_image_bytes, IMAGE_MAGIC, "image")
        try:
            im = Image.open(io.BytesIO(raw))
            im.verify()
            im = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
        except Exception:
            raise HTTPException(status_code=415, detail="unreadable image")
        im.thumbnail((1024, 1024))
        out.append(im)
    return out


@app.post("/v1/image-embed", dependencies=[Depends(auth), Depends(enabled("image"))])
async def image_embed(body: ImagesIn):
    images = _open_images(body.images_b64)
    loop = asyncio.get_event_loop()
    vecs = await loop.run_in_executor(None, registry.image_embedder().images, images)
    return {"model": settings.image_model, "dim": int(vecs.shape[1]), "vectors": np.round(vecs, 6).tolist()}


@app.post("/v1/image-text-embed", dependencies=[Depends(auth), Depends(enabled("image"))])
async def image_text_embed(body: ImageTextIn):
    loop = asyncio.get_event_loop()
    vecs = await loop.run_in_executor(None, registry.image_embedder().texts, body.texts)
    return {"model": settings.image_model, "dim": int(vecs.shape[1]), "vectors": np.round(vecs, 6).tolist()}


@app.post("/v1/nli", dependencies=[Depends(auth), Depends(enabled("nli"))])
async def nli(body: NLIIn):
    loop = asyncio.get_event_loop()
    scores = await loop.run_in_executor(None, registry.nli().score, [tuple(p) for p in body.pairs])
    return {"model": settings.nli_model, "scores": scores}


@app.post("/v1/guard", dependencies=[Depends(auth), Depends(enabled("guard"))])
async def guard(body: GuardIn):
    loop = asyncio.get_event_loop()
    out = {}
    if "injection" in body.checks and body.response is None:
        out["injection"] = (await loop.run_in_executor(None, registry.injection().score, [body.text]))[0]
    if "safety" in body.checks:
        out["safety"] = await loop.run_in_executor(None, registry.safety().classify, body.text, body.response)
    return out
