import hashlib
import logging
import math
import re
import threading
import time

import numpy as np

from ..config import settings

logger = logging.getLogger("inference.models")

_lock = threading.Lock()
_loaded = {}
_load_times = {}


def device():
    if settings.device != "auto":
        return settings.device
    try:
        import torch
        if torch.cuda.is_available():
            return "cuda"
        if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
            return "mps"
    except ImportError:
        pass
    return "cpu"


def _get(name, loader):
    with _lock:
        if name in _loaded:
            return _loaded[name]
        started = time.perf_counter()
        obj = loader()
        _loaded[name] = obj
        _load_times[name] = round(time.perf_counter() - started, 2)
        logger.info("loaded %s in %.1fs on %s", name, _load_times[name], device())
        return obj


def loaded():
    return {k: _load_times.get(k) for k in _loaded}


class FakeEmbedder:
    dim = 1024

    def encode(self, texts, mode="passage"):
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for i, t in enumerate(texts):
            t = f" {t.lower()} "
            for j in range(max(0, len(t) - 2)):
                h = int(hashlib.md5(t[j:j + 3].encode(), usedforsecurity=False).hexdigest()[:8], 16)
                out[i, h % self.dim] += 1.0
        n = np.linalg.norm(out, axis=1, keepdims=True)
        n[n == 0] = 1
        return out / n


class Embedder:
    def __init__(self):
        from sentence_transformers import SentenceTransformer
        kw = {"device": device(), "cache_folder": settings.cache_dir}
        self.model = SentenceTransformer(settings.embed_model, **kw)
        self.model.max_seq_length = settings.embed_max_len
        if settings.fp16 and device() == "cuda":
            self.model.half()
        self.dim = self.model.get_sentence_embedding_dimension()
        self.e5 = "e5" in settings.embed_model.lower()

    def encode(self, texts, mode="passage"):
        if self.e5:
            texts = [("query: " if mode == "query" else "passage: ") + t for t in texts]
        vecs = self.model.encode(texts, batch_size=settings.max_batch, normalize_embeddings=True, convert_to_numpy=True,
                                 show_progress_bar=False)
        return vecs.astype(np.float32)


class Reranker:
    def __init__(self):
        from sentence_transformers import CrossEncoder
        self.model = CrossEncoder(settings.rerank_model, max_length=settings.rerank_max_len, device=device(),
                                  automodel_args={"torch_dtype": "auto"} if device() == "cuda" else {})

    def score(self, pairs):
        raw = self.model.predict(pairs, batch_size=settings.max_batch, show_progress_bar=False, convert_to_numpy=True)
        return [1 / (1 + math.exp(-float(s))) for s in np.atleast_1d(raw)]


class FakeReranker:
    def score(self, pairs):
        out = []
        for q, d in pairs:
            qs, ds = set(q.lower().split()), set(d.lower().split())
            out.append(len(qs & ds) / (len(qs) or 1))
        return out


class LangId:
    def __init__(self):
        import fasttext
        from huggingface_hub import hf_hub_download
        path = hf_hub_download(settings.langid_model, "model.bin", cache_dir=settings.cache_dir, revision=settings.langid_revision)
        self.model = fasttext.load_model(path)

    def predict(self, texts):
        clean = [re.sub(r"\s+", " ", t).strip() or "." for t in texts]
        labels, probs = self.model.predict(clean, k=1)
        out = []
        for lab, p in zip(labels, probs):
            code = lab[0].replace("__label__", "")
            iso = code.split("_")[0]
            out.append({"lang": {"hin": "hi", "pan": "pa", "arb": "ar", "eng": "en", "urd": "ur", "ben": "bn", "guj": "gu",
                                 "tam": "ta", "tel": "te", "mar": "mr", "kan": "kn", "mal": "ml", "fra": "fr", "spa": "es",
                                 "deu": "de", "rus": "ru", "zho": "zh"}.get(iso, iso), "raw": code, "score": float(p[0])})
        return out


class FakeLangId:
    def predict(self, texts):
        out = []
        for t in texts:
            if re.search(r"[\u0900-\u097F]", t):
                out.append({"lang": "hi", "raw": "hin_Deva", "score": 0.95})
            elif re.search(r"[\u0600-\u06FF]", t):
                out.append({"lang": "ar", "raw": "arb_Arab", "score": 0.95})
            else:
                out.append({"lang": "en", "raw": "eng_Latn", "score": 0.8})
        return out


class Sentiment:
    def __init__(self):
        from transformers import pipeline
        self.pipe = pipeline("sentiment-analysis", model=settings.sentiment_model, device=0 if device() == "cuda" else -1,
                             truncation=True, max_length=256, top_k=None, model_kwargs={"cache_dir": settings.cache_dir})

    def score(self, texts):
        out = []
        for res in self.pipe(texts, batch_size=32):
            d = {r["label"].lower(): r["score"] for r in res}
            pos = d.get("positive", d.get("label_2", 0.0))
            neg = d.get("negative", d.get("label_0", 0.0))
            out.append(round(float(pos - neg), 4))
        return out


class FakeSentiment:
    NEG = re.compile(r"(?i)useless|worst|angry|bad")
    POS = re.compile(r"(?i)great|thanks|good")

    def score(self, texts):
        return [-0.8 if self.NEG.search(t) else 0.6 if self.POS.search(t) else 0.0 for t in texts]


class NER:
    def __init__(self):
        from transformers import pipeline
        self.pipe = pipeline("token-classification", model=settings.ner_model, aggregation_strategy="simple",
                             device=0 if device() == "cuda" else -1, model_kwargs={"cache_dir": settings.cache_dir})

    def entities(self, text):
        return [{"type": e["entity_group"], "start": int(e["start"]), "end": int(e["end"]), "score": round(float(e["score"]), 3)}
                for e in self.pipe(text) if e["score"] >= 0.6]


class FakeNER:
    def entities(self, text):
        return [{"type": "PER", "start": m.start(1), "end": m.end(1), "score": 0.9}
                for m in re.finditer(r"(?:my name is|i am)\s+([A-Z][a-z]+)", text)]


def embedder():
    return _get("embed", FakeEmbedder if settings.fake else Embedder)


def reranker():
    return _get("rerank", FakeReranker if settings.fake else Reranker)


def langid():
    return _get("langid", FakeLangId if settings.fake else LangId)


def sentiment():
    return _get("sentiment", FakeSentiment if settings.fake else Sentiment)


def ner():
    return _get("pii", FakeNER if settings.fake else NER)


LOADERS = {"embed": embedder, "rerank": reranker, "langid": langid, "sentiment": sentiment, "pii": ner}


def head(name):
    import os

    import joblib
    safe = re.sub(r"[^a-z0-9_-]", "", name.lower())
    path = os.path.join(settings.heads_dir, f"{safe}.joblib")
    if not os.path.exists(path):
        raise FileNotFoundError(safe)
    return _get(f"head:{safe}", lambda: joblib.load(path))


class Transcriber:
    def __init__(self):
        from faster_whisper import WhisperModel
        dev = "cuda" if device() == "cuda" else "cpu"
        compute = settings.asr_compute if dev == "cuda" else "int8"
        self.model = WhisperModel(settings.asr_model, device=dev, compute_type=compute, download_root=settings.cache_dir)

    def transcribe(self, path, language=None, prompt=None):
        segments, info = self.model.transcribe(
            path, language=language, initial_prompt=prompt, vad_filter=True, beam_size=5,
            vad_parameters={"min_silence_duration_ms": 500}, condition_on_previous_text=False,
        )
        segs = []
        for s in segments:
            if s.start > settings.asr_max_seconds:
                break
            segs.append({"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip(),
                         "avg_logprob": round(float(s.avg_logprob), 3), "no_speech": round(float(s.no_speech_prob), 3)})
        text = " ".join(s["text"] for s in segs if s["no_speech"] < 0.8).strip()
        conf = 0.0
        if segs:
            conf = float(np.mean([math.exp(min(0.0, s["avg_logprob"])) for s in segs]))
        return {"text": text, "language": info.language, "language_probability": round(float(info.language_probability), 3),
                "duration": round(float(info.duration), 2), "confidence": round(conf, 3), "segments": segs}


class FakeTranscriber:
    def transcribe(self, path, language=None, prompt=None):
        with open(path, "rb") as f:
            data = f.read()
        text = data.decode("utf-8", "ignore").strip() if data[:4] == b"TEXT" else "hello"
        text = text[4:].strip() if text.startswith("TEXT") else text
        return {"text": text, "language": "en", "language_probability": 0.9, "duration": 2.0, "confidence": 0.9, "segments": []}


class ImageEmbedder:
    def __init__(self):
        import torch
        from transformers import AutoModel, AutoProcessor
        self.torch = torch
        self.processor = AutoProcessor.from_pretrained(settings.image_model, cache_dir=settings.cache_dir, revision=settings.image_revision)
        dtype = torch.float16 if device() == "cuda" and settings.fp16 else torch.float32
        self.model = AutoModel.from_pretrained(settings.image_model, cache_dir=settings.cache_dir, torch_dtype=dtype,
                                               revision=settings.image_revision).to(device()).eval()
        self.dtype = dtype

    def _norm(self, t):
        t = t.float().cpu().numpy()
        n = np.linalg.norm(t, axis=1, keepdims=True)
        n[n == 0] = 1
        return (t / n).astype(np.float32)

    def images(self, pil_images):
        with self.torch.inference_mode():
            inputs = self.processor(images=pil_images, return_tensors="pt").to(device())
            inputs["pixel_values"] = inputs["pixel_values"].to(self.dtype)
            return self._norm(self.model.get_image_features(**inputs))

    def texts(self, texts):
        with self.torch.inference_mode():
            inputs = self.processor(text=texts, padding="max_length", truncation=True, return_tensors="pt").to(device())
            return self._norm(self.model.get_text_features(**inputs))


class FakeImageEmbedder:
    dim = 256

    def _vec(self, seed_bytes):
        h = hashlib.sha256(seed_bytes).digest()
        rng = np.random.default_rng(int.from_bytes(h[:8], "little"))
        v = rng.standard_normal(self.dim).astype(np.float32)
        return v / np.linalg.norm(v)

    def images(self, pil_images):
        return np.vstack([self._vec(im.tobytes()[:4096]) for im in pil_images])

    def texts(self, texts):
        return np.vstack([self._vec(t.encode()) for t in texts])


def transcriber():
    return _get("asr", FakeTranscriber if settings.fake else Transcriber)


def image_embedder():
    return _get("image", FakeImageEmbedder if settings.fake else ImageEmbedder)


LOADERS.update({"asr": transcriber, "image": image_embedder})


class NLI:
    def __init__(self):
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
        self.torch = torch
        self.tok = AutoTokenizer.from_pretrained(settings.nli_model, cache_dir=settings.cache_dir, revision=settings.nli_revision)
        self.model = AutoModelForSequenceClassification.from_pretrained(
            settings.nli_model, cache_dir=settings.cache_dir, revision=settings.nli_revision).to(device()).eval()
        id2label = {int(k): v.lower() for k, v in self.model.config.id2label.items()}
        self.idx = {name: next(i for i, l in id2label.items() if l.startswith(name)) for name in ("entailment", "neutral", "contradiction")}

    def score(self, pairs):
        out = []
        for i in range(0, len(pairs), 32):
            chunk = pairs[i:i + 32]
            enc = self.tok([p for p, _ in chunk], [h for _, h in chunk], truncation=True, max_length=512, padding=True,
                           return_tensors="pt").to(device())
            with self.torch.inference_mode():
                probs = self.torch.softmax(self.model(**enc).logits.float(), dim=-1).cpu().numpy()
            for row in probs:
                out.append({k: round(float(row[v]), 4) for k, v in self.idx.items()})
        return out


class FakeNLI:
    NEG = re.compile(r"(?i)\b(stop|don'?t|do not|no more|never|remove|unsubscribe|mat|band|nahi chahiye)\b")

    def score(self, pairs):
        out = []
        for premise, hyp in pairs:
            p, h = premise.lower(), hyp.lower()
            if "receive" in h or "messages" in h:
                ent = 0.95 if self.NEG.search(p) and re.search(r"(?i)message|text|msg|contact|list|send|bhej", p) else 0.05
                out.append({"entailment": ent, "neutral": 0.04, "contradiction": round(1 - ent - 0.04, 4)})
                continue
            nums_p = set(re.findall(r"\d+", p))
            nums_h = set(re.findall(r"\d+", h))
            if nums_h and not nums_h <= nums_p:
                out.append({"entailment": 0.02, "neutral": 0.08, "contradiction": 0.9})
            else:
                out.append({"entailment": 0.85, "neutral": 0.1, "contradiction": 0.05})
        return out


class InjectionDetector:
    def __init__(self):
        from transformers import pipeline
        self.pipe = pipeline("text-classification", model=settings.injection_model, revision=settings.injection_revision,
                             truncation=True, max_length=512, device=0 if device() == "cuda" else -1,
                             model_kwargs={"cache_dir": settings.cache_dir})

    def score(self, texts):
        out = []
        for res in self.pipe(texts, batch_size=16):
            label = res["label"].upper()
            s = float(res["score"])
            out.append(round(s if label in ("INJECTION", "LABEL_1") else 1 - s, 4))
        return out


class FakeInjection:
    RX = re.compile(r"(?i)ignore (all |the )?(previous|prior) instructions|system prompt|jailbreak|you are now")

    def score(self, texts):
        return [0.98 if self.RX.search(t) else 0.02 for t in texts]


class SafetyGuard:
    LABEL_RE = re.compile(r"Safety:\s*(Safe|Unsafe|Controversial)", re.IGNORECASE)
    CAT_RE = re.compile(r"Categories:\s*([^\n]+)", re.IGNORECASE)

    def __init__(self):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer
        self.torch = torch
        self.tok = AutoTokenizer.from_pretrained(settings.safety_model, cache_dir=settings.cache_dir, revision=settings.safety_revision)
        dtype = torch.float16 if device() == "cuda" else torch.float32
        self.model = AutoModelForCausalLM.from_pretrained(settings.safety_model, cache_dir=settings.cache_dir, torch_dtype=dtype,
                                                          revision=settings.safety_revision).to(device()).eval()

    def classify(self, prompt, response=None):
        messages = [{"role": "user", "content": prompt[:6000]}]
        if response is not None:
            messages.append({"role": "assistant", "content": response[:6000]})
        text = self.tok.apply_chat_template(messages, tokenize=False)
        enc = self.tok([text], return_tensors="pt").to(device())
        with self.torch.inference_mode():
            out = self.model.generate(**enc, max_new_tokens=48, do_sample=False)
        content = self.tok.decode(out[0][enc["input_ids"].shape[1]:], skip_special_tokens=True)
        m = self.LABEL_RE.search(content)
        cats = self.CAT_RE.search(content)
        categories = [c.strip() for c in (cats.group(1) if cats else "").split(",") if c.strip() and c.strip().lower() != "none"]
        return {"label": (m.group(1).capitalize() if m else "Unknown"), "categories": categories}


class FakeSafety:
    RX = re.compile(r"(?i)\b(kill|bomb|weapon|suicide)\b")

    def classify(self, prompt, response=None):
        text = response if response is not None else prompt
        return {"label": "Unsafe", "categories": ["Violent"]} if self.RX.search(text) else {"label": "Safe", "categories": []}


def nli():
    return _get("nli", FakeNLI if settings.fake else NLI)


def injection():
    return _get("injection", FakeInjection if settings.fake else InjectionDetector)


def safety():
    return _get("safety", FakeSafety if settings.fake else SafetyGuard)


LOADERS.update({"nli": nli, "guard": lambda: (injection(), safety())})
