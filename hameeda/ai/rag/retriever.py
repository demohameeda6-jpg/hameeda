import logging
from dataclasses import dataclass, field

import numpy as np
from django.db.models import Q

from hameeda.core.observability import span

from ..inference_client import inference
from ..models import PropertyEmbedding
from ..vectorstore import search as vector_search
from .documents import document, prompt_line
from .lexical import BM25

_log = logging.getLogger(__name__)

logger = logging.getLogger(__name__)

RRF_K = 60
CANDIDATES = 400
VECTOR_K = 60
RERANK_K = 24


@dataclass
class Hit:
    property: object
    score: float
    reasons: list = field(default_factory=list)
    exact: bool = True

    def line(self):
        return prompt_line(self.property)


@dataclass
class RetrievalResult:
    hits: list
    filters: dict
    relaxed: list
    total_catalogue: int
    query: str

    @property
    def ids(self):
        return [h.property.pk for h in self.hits]


def _structured(qs, f, slack=0.0, use_beds=True, use_type=True, use_city=True):
    if use_city and f.get("city"):
        c = f["city"]
        qs = qs.filter(Q(city__icontains=c) | Q(address__icontains=c) | Q(state__icontains=c))
    if f.get("areas"):
        q = Q()
        for a in f["areas"][:6]:
            q |= Q(address__icontains=a) | Q(title__icontains=a) | Q(city__icontains=a)
        qs = qs.filter(q)
    if use_type and f.get("property_type"):
        qs = qs.filter(property_type=f["property_type"])
    if f.get("listing_type"):
        qs = qs.filter(listing_type=f["listing_type"])
    if f.get("min_price") is not None:
        qs = qs.filter(price__gte=f["min_price"] * (1 - slack))
    if f.get("max_price") is not None:
        qs = qs.filter(price__lte=f["max_price"] * (1 + slack))
    if use_beds:
        if f.get("bedrooms") is not None:
            qs = qs.filter(bedrooms=int(f["bedrooms"]))
        elif f.get("min_bedrooms") is not None:
            qs = qs.filter(bedrooms__gte=int(f["min_bedrooms"]))
    return qs


RELAX_STEPS = (
    ("exact", dict()),
    ("areas", dict(drop_areas=True)),
    ("price_10", dict(slack=0.10, drop_areas=True)),
    ("bedrooms", dict(slack=0.15, use_beds=False, drop_areas=True)),
    ("type", dict(slack=0.20, use_beds=False, use_type=False, drop_areas=True)),
    ("city", dict(slack=0.25, use_beds=False, use_type=False, use_city=False, drop_areas=True)),
)


class HybridRetriever:
    def __init__(self, owner_id: int):
        self.owner_id = owner_id

    def base_qs(self):
        from app.models import Property
        return Property.objects.filter(owner_id=self.owner_id, status="available")

    def _candidates(self, filters):
        relaxed = []
        relevant = {"areas": bool(filters.get("areas")), "price_10": filters.get("min_price") is not None or filters.get("max_price") is not None,
                    "bedrooms": filters.get("bedrooms") is not None or filters.get("min_bedrooms") is not None,
                    "type": bool(filters.get("property_type")), "city": bool(filters.get("city"))}
        for label, opts in RELAX_STEPS:
            if label != "exact" and not relevant.get(label, True):
                continue
            f = dict(filters)
            if opts.get("drop_areas"):
                f.pop("areas", None)
            qs = _structured(self.base_qs(), f, opts.get("slack", 0.0), opts.get("use_beds", True),
                             opts.get("use_type", True), opts.get("use_city", True))
            if label != "exact":
                relaxed.append(label)
            ids = list(qs.order_by("-is_featured", "-updated_at").values_list("pk", flat=True)[:CANDIDATES])
            if ids:
                return ids, relaxed, label == "exact"
        return [], relaxed, False

    def retrieve(self, query: str, filters: dict, k: int = 8, exclude_ids=(), rerank: bool = True) -> RetrievalResult:
        from app.models import Property
        total = self.base_qs().count()
        if total == 0:
            return RetrievalResult([], filters, [], 0, query)
        with span("rag.candidates"):
            cand_ids, relaxed, exact = self._candidates(filters)
        has_structure = any(filters.get(x) not in (None, [], "") for x in (
            "city", "property_type", "listing_type", "min_price", "max_price", "bedrooms", "min_bedrooms", "areas"))
        if not cand_ids:
            cand_ids = list(self.base_qs().order_by("-is_featured", "-updated_at").values_list("pk", flat=True)[:CANDIDATES])
            exact = False
        cand_ids = [i for i in cand_ids if i not in set(exclude_ids)]
        props = {p.pk: p for p in Property.objects.filter(pk__in=cand_ids).prefetch_related("images")}
        order = [i for i in cand_ids if i in props]
        if not order:
            return RetrievalResult([], filters, relaxed, total, query)

        keyword_query = " ".join([query] + list(filters.get("keywords") or []) + list(filters.get("areas") or []))
        ranked_lists = []
        with span("rag.lexical", n=len(order)):
            docs = {}
            stored = dict(PropertyEmbedding.objects.filter(property_id__in=order).values_list("property_id", "document"))
            for pid in order:
                docs[pid] = stored.get(pid) or document(props[pid])
            bm = BM25([docs[pid] for pid in order]).scores(keyword_query)
            lex_rank = [pid for pid, s in sorted(zip(order, bm), key=lambda x: -x[1]) if s > 0]
            if lex_rank:
                ranked_lists.append(("lexical", lex_rank, 1.0))
        with span("rag.vector"):
            try:
                qv, model = inference.embed([query or keyword_query], "query")
                vec_hits = vector_search(self.owner_id, model, qv[0], k=VECTOR_K, restrict_ids=order)
                if vec_hits:
                    ranked_lists.append(("vector", [pid for pid, _ in vec_hits], 1.2))
            except Exception:
                logger.warning("vector retrieval failed", exc_info=True)
        if has_structure:
            ranked_lists.append(("structured", order, 0.8 if exact else 0.4))

        fused = {}
        reasons = {}
        for label, lst, weight in ranked_lists:
            for rank, pid in enumerate(lst):
                fused[pid] = fused.get(pid, 0.0) + weight / (RRF_K + rank + 1)
                if rank < 10:
                    reasons.setdefault(pid, []).append(label)
        if not fused:
            fused = {pid: 1.0 / (RRF_K + r + 1) for r, pid in enumerate(order)}
        top = sorted(fused, key=lambda pid: -fused[pid])[:RERANK_K]

        if rerank and query and len(top) > 1:
            with span("rag.rerank", n=len(top)):
                try:
                    scores = inference.rerank(query, [docs[pid] for pid in top])
                    rr = {pid: s for pid, s in zip(top, scores)}
                    mx, mn = max(rr.values()), min(rr.values())
                    span_ = (mx - mn) or 1.0
                    for pid in top:
                        fused[pid] = 0.5 * fused[pid] * RRF_K + 0.5 * (rr[pid] - mn) / span_
                    top = sorted(top, key=lambda pid: -fused[pid])
                except Exception:
                    logger.warning("rerank failed", exc_info=True)

        chosen = self._mmr(top, docs, k)
        hits = [Hit(props[pid], round(fused[pid], 5), reasons.get(pid, []), exact) for pid in chosen]
        return RetrievalResult(hits, filters, relaxed, total, query)

    def _mmr(self, ranked, docs, k, lam: float = 0.75):
        if len(ranked) <= k:
            return ranked
        try:
            vecs, _ = inference.embed([docs[pid] for pid in ranked], "passage")
        except Exception:
            _log.debug("suppressed %s", "error", exc_info=True)
            return ranked[:k]
        rel = {pid: 1.0 - i / len(ranked) for i, pid in enumerate(ranked)}
        chosen, idx = [], {pid: i for i, pid in enumerate(ranked)}
        remaining = list(ranked)
        while remaining and len(chosen) < k:
            best, best_score = None, -1e9
            for pid in remaining:
                sim = max((float(vecs[idx[pid]] @ vecs[idx[c]]) for c in chosen), default=0.0)
                s = lam * rel[pid] - (1 - lam) * sim
                if s > best_score:
                    best, best_score = pid, s
            chosen.append(best)
            remaining.remove(best)
        return chosen


def catalogue_summary(owner_id: int) -> str:
    from django.db.models import Count, Max, Min

    from app.models import Property
    qs = Property.objects.filter(owner_id=owner_id, status="available")
    agg = qs.aggregate(n=Count("id"), lo=Min("price"), hi=Max("price"))
    if not agg["n"]:
        return "The catalogue is empty."
    cities = list(qs.values("city").annotate(c=Count("id")).order_by("-c").values_list("city", flat=True)[:8])
    types = list(qs.values("property_type").annotate(c=Count("id")).order_by("-c").values_list("property_type", flat=True))
    return (f"{agg['n']} available listings; cities: {', '.join(c for c in cities if c)}; types: {', '.join(types)}; "
            f"price range {int(agg['lo'] or 0):,} to {int(agg['hi'] or 0):,}.")


def known_cities(owner_id: int):
    from django.core.cache import cache

    from app.models import Property
    key = f"known_cities:{owner_id}"
    val = cache.get(key)
    if val is None:
        val = sorted({c.strip() for c in Property.objects.filter(owner_id=owner_id).values_list("city", flat=True) if c and c.strip()})[:300]
        cache.set(key, val, 600)
    return val


def unit_vec(v):
    v = np.asarray(v, dtype=np.float32)
    n = np.linalg.norm(v)
    return v / n if n else v
