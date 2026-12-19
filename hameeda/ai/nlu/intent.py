import io
import logging
import re
import threading
from dataclasses import dataclass

import numpy as np

from ..inference_client import inference

_log = logging.getLogger(__name__)

logger = logging.getLogger(__name__)

INTENTS = (
    "greeting", "property_search", "property_question", "booking_request", "reschedule", "cancel_booking",
    "price_negotiation", "human_request", "complaint", "ready_to_buy", "calculator", "legal_or_loan",
    "contact_share", "thanks_bye", "smalltalk", "off_topic", "opt_out", "spam",
)

SEEDS = {
    "greeting": ["hi", "hello", "hey there", "good morning", "namaste", "salam", "hii", "hello ji", "marhaba"],
    "property_search": ["looking for a 2bhk flat in noida", "need a house on rent in sector 20", "any plots under 50 lakh",
                        "3 bhk villa in dubai marina", "mujhe 2bhk chahiye mohali mein", "show me apartments for sale",
                        "do you have office space for rent", "i want to buy a flat near the airport", "studio apartment budget 5000 aed"],
    "property_question": ["does it have parking", "what is the carpet area", "is it east facing", "how old is the building",
                          "which floor is it on", "is the society gated", "any lift in the building", "what amenities are there"],
    "booking_request": ["can i visit tomorrow", "book a site visit on saturday", "i want to see the flat this weekend",
                        "schedule a viewing at 5 pm", "kal dekhne aa sakta hu", "can we meet on monday at 11"],
    "reschedule": ["can we move the visit to sunday", "reschedule my appointment", "change the time to 6 pm", "visit ka time badal do"],
    "cancel_booking": ["cancel my visit", "i can't come tomorrow cancel it", "please cancel the appointment"],
    "price_negotiation": ["can you reduce the price", "any discount", "what is the final price", "best rate please",
                          "too expensive can you do 70 lakh", "thoda kam karo", "is the price negotiable"],
    "human_request": ["i want to talk to the agent", "can a real person call me", "connect me to the owner",
                      "agent se baat karni hai", "are you a bot i want a human", "please call me"],
    "complaint": ["this is useless", "you are not answering my question", "worst service", "i am frustrated", "bakwas hai"],
    "ready_to_buy": ["i will take it", "ready to pay the token amount", "let's finalise the deal", "send me the agreement"],
    "calculator": ["what will be my emi", "how much stamp duty", "calculate loan for 50 lakh", "rental yield of this flat",
                   "rent vs buy which is better"],
    "legal_or_loan": ["is the property rera approved", "which bank gives loan", "is the title clear", "documents needed for registry",
                      "is there an oc", "what are the legal charges"],
    "contact_share": ["my number is 9876543210", "email me at ravi@gmail.com", "you can reach me on whatsapp"],
    "thanks_bye": ["thanks", "thank you so much", "ok bye", "great thanks", "shukriya", "dhanyawad", "ok noted"],
    "smalltalk": ["how are you", "who are you", "what is your name", "are you a robot", "kaise ho"],
    "off_topic": ["what is the capital of france", "write me a poem", "who won the cricket match", "solve this math problem",
                  "tell me a joke", "write python code"],
    "opt_out": ["stop", "unsubscribe", "don't message me again", "remove my number", "band karo messages", "stop sending"],
    "spam": ["earn money fast click here", "crypto investment opportunity", "visit my website for followers"],
}

RULES = (
    ("opt_out", re.compile(r"^\s*(stop|unsubscribe|stop all|opt ?out|remove me|band karo)\s*[.!]*\s*$", re.IGNORECASE)),
    ("thanks_bye", re.compile(r"^\s*(ok(ay)?|thanks?|thank you|thx|ty|bye|shukriya|dhanyawad|noted|great|cool)\W*\s*$", re.IGNORECASE)),
    ("greeting", re.compile(r"^\s*(hi+|hello+|hey+|namaste|salam|marhaba|good (morning|evening|afternoon))\W*\s*$", re.IGNORECASE)),
)


@dataclass
class IntentResult:
    label: str
    confidence: float
    scores: dict
    source: str

    def top(self, n=3):
        return sorted(self.scores.items(), key=lambda kv: -kv[1])[:n]


class IntentClassifier:
    def __init__(self):
        self._lock = threading.Lock()
        self._protos = None
        self._proto_model = None
        self._head = None
        self._head_version = None

    def _prototypes(self):
        model = inference.embed_model
        with self._lock:
            if self._protos is not None and self._proto_model == model:
                return self._protos
        labels, texts = [], []
        for label, examples in SEEDS.items():
            for e in examples:
                labels.append(label)
                texts.append(e)
        vecs, used = inference.embed(texts, "query")
        protos = {}
        for label in SEEDS:
            idx = [i for i, l in enumerate(labels) if l == label]
            v = vecs[idx].mean(axis=0)
            protos[label] = v / (np.linalg.norm(v) or 1.0)
        with self._lock:
            self._protos, self._proto_model = protos, used
        return protos

    def _load_head(self):
        try:
            from ..models import ClassifierArtifact
            art = ClassifierArtifact.objects.filter(kind="intent", is_active=True, org_id__isnull=True).order_by("-version").first()
        except Exception:
            _log.debug("suppressed %s", "error", exc_info=True)
            return None
        if art is None:
            return None
        if self._head is not None and self._head_version == art.version:
            return self._head
        if art.embed_model != inference.embed_model:
            return None
        try:
            import joblib
            head = joblib.load(io.BytesIO(bytes(art.blob)))
        except Exception:
            logger.warning("intent head %s could not be loaded", art.version, exc_info=True)
            return None
        with self._lock:
            self._head, self._head_version = head, art.version
        return head

    def classify(self, text: str, context_hint: str = "") -> IntentResult:
        t = (text or "").strip()
        if not t:
            return IntentResult("smalltalk", 0.0, {}, "empty")
        for label, rx in RULES:
            if rx.match(t):
                return IntentResult(label, 0.97, {label: 0.97}, "rule")
        from app import handover as ho
        reason = ho.detect_reason(t)
        rule_label = {"human": "human_request", "negotiation": "price_negotiation", "upset": "complaint", "ready": "ready_to_buy"}.get(reason)
        query = f"{context_hint}\n{t}" if context_hint else t
        vec, _ = inference.embed([query], "query")
        head = self._load_head()
        if head is not None:
            try:
                probs = head.predict_proba(vec)[0]
                scores = {str(c): float(p) for c, p in zip(head.classes_, probs)}
                label = max(scores, key=scores.get)
                if rule_label and scores.get(rule_label, 0) > 0.15:
                    label = rule_label
                return IntentResult(label, scores[label] if label in scores else 0.9, scores, "trained")
            except Exception:
                logger.warning("intent head failed", exc_info=True)
        protos = self._prototypes()
        sims = {label: float(vec[0] @ p) for label, p in protos.items()}
        arr = np.array(list(sims.values()))
        exp = np.exp((arr - arr.max()) * 12)
        probs = exp / exp.sum()
        scores = dict(zip(sims.keys(), probs.tolist()))
        label = max(scores, key=scores.get)
        conf = scores[label]
        if rule_label:
            return IntentResult(rule_label, max(conf, 0.85), scores, "rule+proto")
        return IntentResult(label, conf, scores, "prototype")


def train_head(examples, embed_batch: int = 128):
    from sklearn.linear_model import LogisticRegression
    from sklearn.model_selection import cross_val_score
    texts = [e[0] for e in examples]
    labels = [e[1] for e in examples]
    for label, seeds in SEEDS.items():
        texts += seeds
        labels += [label] * len(seeds)
    chunks = [inference.embed(texts[i:i + embed_batch], "query")[0] for i in range(0, len(texts), embed_batch)]
    X = np.vstack(chunks)
    clf = LogisticRegression(max_iter=2000, C=4.0, class_weight="balanced")
    folds = min(5, min(labels.count(l) for l in set(labels)))
    acc = float(np.mean(cross_val_score(clf, X, labels, cv=folds))) if folds >= 2 else None
    clf.fit(X, labels)
    return clf, {"n": len(texts), "classes": sorted(set(labels)), "cv_accuracy": acc}


classifier = IntentClassifier()
