import logging
from dataclasses import asdict

from django.db import transaction
from django.utils import timezone

from hameeda.core.validators import clean_email, normalize_phone

from ..models import CustomerProfile
from ..nlu.slots import Slots

logger = logging.getLogger(__name__)


def get(conv) -> CustomerProfile:
    obj, _ = CustomerProfile.objects.get_or_create(conversation=conv)
    return obj


def slots_of(profile: CustomerProfile) -> Slots:
    data = {k: v for k, v in (profile.slots or {}).items() if k in Slots.__dataclass_fields__}
    return Slots(**data)


def update(conv, slots: Slots | None = None, intent: str | None = None, language=None, sentiment: float = None,
           shared_ids=(), country: str = "in") -> CustomerProfile:
    with transaction.atomic():
        p, _ = CustomerProfile.objects.select_for_update().get_or_create(conversation=conv)
        fields = []
        if slots is not None:
            merged = slots_of(p).merge(slots)
            data = asdict(merged)
            for k in ("name", "phone", "email"):
                data.pop(k, None)
            p.slots = data
            fields.append("slots")
            if slots.name and not p.name:
                p.name = slots.name[:150]
                fields.append("name")
            if slots.phone:
                phone = normalize_phone(slots.phone, country)
                if phone and phone != p.phone:
                    p.phone = phone
                    fields.append("phone")
            if slots.email:
                email = clean_email(slots.email)
                if email and email != p.email:
                    p.email = email
                    fields.append("email")
        if intent:
            counts = dict(p.intents or {})
            counts[intent] = counts.get(intent, 0) + 1
            p.intents = counts
            fields.append("intents")
        if language is not None and language.code not in ("und", ""):
            p.language = language.code + ("-Latn" if language.romanized else "")
            p.script = language.script
            fields += ["language", "script"]
        if sentiment is not None:
            p.sentiment = round(0.6 * sentiment + 0.4 * (p.sentiment or 0.0), 3)
            fields.append("sentiment")
        if shared_ids:
            ids = list(dict.fromkeys(list(shared_ids) + list(p.shared_property_ids or [])))[:30]
            p.shared_property_ids = ids
            fields.append("shared_property_ids")
        if fields:
            p.save(update_fields=list(set(fields)) + ["updated_at"])
        return p


def opt_back_in(conv, actor=None):
    from ..consent import Decision, apply
    return apply(conv, Decision("opt_in", 1.0, "agent" if actor else "system", "opt_back_in"), actor_id=getattr(actor, "pk", None))
