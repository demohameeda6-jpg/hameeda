import io
import logging
import math
import threading
from dataclasses import dataclass

import numpy as np

_log = logging.getLogger(__name__)

logger = logging.getLogger(__name__)

FEATURES = (
    "n_user_msgs", "n_assistant_msgs", "has_budget", "has_location", "has_bedrooms", "has_property_type",
    "shared_phone", "shared_email", "visit_booked", "visit_completed", "asked_price", "asked_visit",
    "negotiation", "ready_signal", "complaint", "opt_out", "off_topic_ratio", "sentiment",
    "hours_since_last", "avg_reply_gap_min", "days_active", "timeline_immediate", "purpose_investment",
    "followups_unanswered", "handover_open",
)

WEIGHTS = {
    "visit_booked": 2.6, "visit_completed": 3.0, "ready_signal": 2.4, "shared_phone": 1.3, "asked_visit": 1.2,
    "asked_price": 0.9, "has_budget": 0.8, "has_location": 0.5, "has_bedrooms": 0.4, "has_property_type": 0.3,
    "negotiation": 1.0, "timeline_immediate": 1.1, "shared_email": 0.5, "purpose_investment": 0.2,
    "complaint": -0.6, "opt_out": -5.0, "off_topic_ratio": -1.8, "followups_unanswered": -0.7,
    "sentiment": 0.6, "handover_open": 0.4,
}
BIAS = -2.2


@dataclass
class LeadScore:
    probability: float
    label: str
    contributions: list
    source: str


def label_for(p: float) -> str:
    if p >= 0.62:
        return "Hot"
    if p >= 0.28:
        return "Warm"
    return "Cold"


def build_features(conv, history, profile=None, intents=None):
    from django.utils import timezone
    user_turns = [m for m in history if m["role"] == "user"]
    asst = [m for m in history if m["role"] == "assistant"]
    slots = (profile.slots if profile else {}) or {}
    intents = intents or (profile.intents if profile else {}) or {}
    total_intents = sum(intents.values()) or 1
    f = dict.fromkeys(FEATURES, 0.0)
    f["n_user_msgs"] = min(len(user_turns), 40)
    f["n_assistant_msgs"] = min(len(asst), 40)
    f["has_budget"] = float(bool(slots.get("max_price") or slots.get("min_price")))
    f["has_location"] = float(bool(slots.get("city") or slots.get("areas")))
    f["has_bedrooms"] = float(slots.get("bedrooms") is not None or slots.get("min_bedrooms") is not None)
    f["has_property_type"] = float(bool(slots.get("property_type")))
    f["shared_phone"] = float(bool(getattr(profile, "phone", "")))
    f["shared_email"] = float(bool(getattr(profile, "email", "")))
    f["asked_price"] = float(intents.get("property_question", 0) + intents.get("calculator", 0) > 0)
    f["asked_visit"] = float(intents.get("booking_request", 0) > 0)
    f["negotiation"] = float(intents.get("price_negotiation", 0) > 0)
    f["ready_signal"] = float(intents.get("ready_to_buy", 0) > 0)
    f["complaint"] = float(intents.get("complaint", 0) > 0)
    f["opt_out"] = float(bool(getattr(profile, "opted_out", False)) or intents.get("opt_out", 0) > 0)
    f["off_topic_ratio"] = (intents.get("off_topic", 0) + intents.get("spam", 0)) / total_intents
    f["sentiment"] = float(getattr(profile, "sentiment", 0.0) or 0.0)
    f["timeline_immediate"] = float(slots.get("timeline") == "immediate")
    f["purpose_investment"] = float(slots.get("purpose") == "investment")
    try:
        from app.models import Booking, Handover
        bookings = Booking.objects.filter(conversation=conv)
        f["visit_booked"] = float(bookings.filter(status__in=("confirmed", "completed")).exists())
        f["visit_completed"] = float(bookings.filter(status="completed").exists())
        f["handover_open"] = float(Handover.objects.filter(conversation=conv, resolved=False).exists())
        f["followups_unanswered"] = float(min(3, conv.followups.filter(sent=True).count()))
        qs = conv.message_qs().exclude(sender__in=("agent", "owner")).exclude(body="").order_by("timestamp")
        stamps = list(qs.values_list("timestamp", flat=True)[:200])
        if stamps:
            now = timezone.now()
            f["hours_since_last"] = min(720.0, (now - stamps[-1]).total_seconds() / 3600)
            f["days_active"] = min(90.0, (stamps[-1] - stamps[0]).total_seconds() / 86400)
            if len(stamps) > 1:
                gaps = [(b - a).total_seconds() / 60 for a, b in zip(stamps, stamps[1:])]
                f["avg_reply_gap_min"] = min(10080.0, sum(gaps) / len(gaps))
    except Exception:
        logger.debug("lead feature db lookups failed", exc_info=True)
    return f


def heuristic(f: dict) -> LeadScore:
    z = BIAS
    contrib = []
    for k, w in WEIGHTS.items():
        v = f.get(k, 0.0)
        z += w * v
        if v:
            contrib.append((k, round(w * v, 3)))
    z += 0.08 * min(f.get("n_user_msgs", 0), 10)
    z -= 0.004 * min(f.get("hours_since_last", 0), 336)
    p = 1 / (1 + math.exp(-z))
    contrib.sort(key=lambda kv: -abs(kv[1]))
    return LeadScore(round(p, 4), label_for(p), contrib[:6], "heuristic")


class LeadModel:
    def __init__(self):
        self._lock = threading.Lock()
        self._model = None
        self._version = None

    def _load(self):
        try:
            from ..models import ClassifierArtifact
            art = ClassifierArtifact.objects.filter(kind="lead", is_active=True).order_by("-version").first()
        except Exception:
            _log.debug("suppressed %s", "error", exc_info=True)
            return None
        if art is None:
            return None
        if self._model is not None and self._version == art.version:
            return self._model
        try:
            import joblib
            model = joblib.load(io.BytesIO(bytes(art.blob)))
        except Exception:
            logger.warning("lead model %s failed to load", art.version, exc_info=True)
            return None
        with self._lock:
            self._model, self._version = model, art.version
        return model

    def score(self, f: dict) -> LeadScore:
        model = self._load()
        if model is None:
            return heuristic(f)
        x = np.array([[f.get(k, 0.0) for k in FEATURES]], dtype=np.float32)
        try:
            p = float(model.predict_proba(x)[0][1])
        except Exception:
            logger.warning("lead model predict failed", exc_info=True)
            return heuristic(f)
        contrib = []
        imp = getattr(getattr(model, "base_estimator", model), "feature_importances_", None)
        if imp is None and hasattr(model, "calibrated_classifiers_"):
            est = model.calibrated_classifiers_[0].estimator
            imp = getattr(est, "feature_importances_", None)
        if imp is not None:
            contrib = sorted(((k, round(float(i) * float(f.get(k, 0.0)), 4)) for k, i in zip(FEATURES, imp) if f.get(k)),
                             key=lambda kv: -abs(kv[1]))[:6]
        if f.get("opt_out"):
            p = min(p, 0.05)
        return LeadScore(round(p, 4), label_for(p), contrib, f"model:v{self._version}")


def train(rows):
    from sklearn.calibration import CalibratedClassifierCV
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.metrics import roc_auc_score
    from sklearn.model_selection import train_test_split
    X = np.array([[r[0].get(k, 0.0) for k in FEATURES] for r in rows], dtype=np.float32)
    y = np.array([int(r[1]) for r in rows])
    if len(set(y)) < 2 or len(y) < 60:
        raise ValueError("need at least 60 labelled conversations with both outcomes")
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.2, stratify=y, random_state=7)
    base = HistGradientBoostingClassifier(max_depth=4, learning_rate=0.08, max_iter=250, l2_regularization=0.5)
    model = CalibratedClassifierCV(base, method="isotonic" if len(y) > 400 else "sigmoid", cv=3)
    model.fit(Xtr, ytr)
    auc = float(roc_auc_score(yte, model.predict_proba(Xte)[:, 1]))
    model.fit(X, y)
    return model, {"n": int(len(y)), "positives": int(y.sum()), "auc": round(auc, 4)}


lead_model = LeadModel()
