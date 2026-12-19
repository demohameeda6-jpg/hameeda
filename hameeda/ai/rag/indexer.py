import logging

from django.db import transaction

from ..inference_client import inference
from ..models import PropertyEmbedding
from ..vectorstore import numpy_index, pg_index, pgvector_available, to_bytes
from .documents import document

logger = logging.getLogger(__name__)

BATCH = 64


def index_properties(props, force: bool = False) -> int:
    props = [p for p in props if p.owner_id]
    if not props:
        return 0
    existing = {e.property_id: e for e in PropertyEmbedding.objects.filter(property_id__in=[p.pk for p in props])}
    model = inference.embed_model
    todo = []
    for p in props:
        doc = document(p)
        h = PropertyEmbedding.hash_of(doc)
        e = existing.get(p.pk)
        if force or e is None or e.content_hash != h or e.model != model:
            todo.append((p, doc, h))
    written = 0
    use_pg = pgvector_available()
    owners = set()
    for i in range(0, len(todo), BATCH):
        chunk = todo[i:i + BATCH]
        vecs, used_model = inference.embed([d for _, d, _ in chunk], "passage")
        with transaction.atomic():
            for (p, doc, h), vec in zip(chunk, vecs):
                e, _ = PropertyEmbedding.objects.update_or_create(
                    property_id=p.pk,
                    defaults={"owner_id": p.owner_id, "model": used_model, "dim": int(vec.shape[0]),
                              "vector": to_bytes(vec), "content_hash": h, "document": doc},
                )
                if use_pg and vec.shape[0] == 1024:
                    try:
                        pg_index.write(e.pk, vec)
                    except Exception:
                        logger.warning("pgvector write failed for property %s", p.pk, exc_info=True)
                owners.add(p.owner_id)
                written += 1
    for o in owners:
        numpy_index.invalidate(o)
    return written


def index_owner(owner_id: int, force: bool = False) -> int:
    from app.models import Property
    total = 0
    qs = Property.objects.filter(owner_id=owner_id).order_by("pk")
    last = 0
    while True:
        batch = list(qs.filter(pk__gt=last)[:500])
        if not batch:
            break
        last = batch[-1].pk
        total += index_properties(batch, force=force)
    return total


def remove(property_id: int, owner_id: int | None = None):
    PropertyEmbedding.objects.filter(property_id=property_id).delete()
    if owner_id:
        numpy_index.invalidate(owner_id)
