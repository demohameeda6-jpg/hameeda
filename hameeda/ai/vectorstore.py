import logging
import threading
import time

import numpy as np
from django.db import connection

from .models import PropertyEmbedding

_log = logging.getLogger(__name__)

logger = logging.getLogger(__name__)

_CACHE_TTL = 120


def pgvector_available() -> bool:
    if connection.vendor != "postgresql":
        return False
    try:
        with connection.cursor() as c:
            c.execute("SELECT 1 FROM pg_extension WHERE extname='vector'")
            if not c.fetchone():
                return False
            c.execute("SELECT 1 FROM information_schema.columns WHERE table_name=%s AND column_name='emb'",
                      [PropertyEmbedding._meta.db_table])
            return bool(c.fetchone())
    except Exception:
        _log.debug("suppressed %s", "error", exc_info=True)
        return False


def to_bytes(vec: np.ndarray) -> bytes:
    return np.asarray(vec, dtype=np.float32).tobytes()


def from_bytes(blob) -> np.ndarray:
    return np.frombuffer(bytes(blob), dtype=np.float32)


class NumpyIndex:
    def __init__(self):
        self._lock = threading.Lock()
        self._cache = {}

    def _load(self, owner_id: int, model: str):
        key = (owner_id, model)
        now = time.time()
        with self._lock:
            hit = self._cache.get(key)
            if hit and now - hit[0] < _CACHE_TTL:
                return hit[1], hit[2]
        rows = list(PropertyEmbedding.objects.filter(owner_id=owner_id, model=model).values_list("property_id", "vector"))
        if not rows:
            ids, mat = [], np.zeros((0, 1), dtype=np.float32)
        else:
            ids = [r[0] for r in rows]
            mat = np.vstack([from_bytes(r[1]) for r in rows])
        with self._lock:
            self._cache[key] = (now, ids, mat)
        return ids, mat

    def invalidate(self, owner_id: int):
        with self._lock:
            for k in [k for k in self._cache if k[0] == owner_id]:
                self._cache.pop(k, None)

    def search(self, owner_id: int, model: str, query: np.ndarray, k: int = 50, restrict_ids=None):
        ids, mat = self._load(owner_id, model)
        if not ids or mat.shape[1] != query.shape[0]:
            return []
        scores = mat @ query
        if restrict_ids is not None:
            allowed = set(restrict_ids)
            mask = np.array([i in allowed for i in ids])
            scores = np.where(mask, scores, -np.inf)
        k = min(k, len(ids))
        top = np.argpartition(-scores, k - 1)[:k]
        top = top[np.argsort(-scores[top])]
        return [(ids[i], float(scores[i])) for i in top if np.isfinite(scores[i])]


class PgVectorIndex:
    def search(self, owner_id: int, model: str, query: np.ndarray, k: int = 50, restrict_ids=None):
        vec = "[" + ",".join(f"{x:.6f}" for x in query.tolist()) + "]"
        sql = (f"SELECT property_id, 1 - (emb <=> %s::vector) AS score FROM {PropertyEmbedding._meta.db_table} "
               "WHERE owner_id = %s AND model = %s")  # nosec B608
        params = [vec, owner_id, model]
        if restrict_ids is not None:
            if not restrict_ids:
                return []
            sql += " AND property_id = ANY(%s)"
            params.append(list(restrict_ids))
        sql += " ORDER BY emb <=> %s::vector LIMIT %s"
        params += [vec, k]
        with connection.cursor() as c:
            if connection.in_atomic_block:
                c.execute("SET LOCAL hnsw.ef_search = 80")
            c.execute(sql, params)
            return [(int(r[0]), float(r[1])) for r in c.fetchall()]

    def write(self, emb_id: int, vec: np.ndarray):
        literal = "[" + ",".join(f"{x:.6f}" for x in vec.tolist()) + "]"
        with connection.cursor() as c:
            c.execute(f"UPDATE {PropertyEmbedding._meta.db_table} SET emb = %s::vector WHERE id = %s", [literal, emb_id])  # nosec B608


numpy_index = NumpyIndex()
pg_index = PgVectorIndex()


def search(owner_id, model, query, k=50, restrict_ids=None):
    if pgvector_available():
        try:
            return pg_index.search(owner_id, model, query, k, restrict_ids)
        except Exception:
            logger.warning("pgvector search failed, using in-process index", exc_info=True)
    return numpy_index.search(owner_id, model, query, k, restrict_ids)
