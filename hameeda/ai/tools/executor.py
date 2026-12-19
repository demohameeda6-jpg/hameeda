import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from django.utils import timezone

from ..rag.documents import prompt_line, public_link
from ..rag.retriever import HybridRetriever
from .specs import NAMES

_log = logging.getLogger(__name__)

logger = logging.getLogger(__name__)

PID_RE = re.compile(r"^P?(\d{1,12})$", re.IGNORECASE)
TOOL_TO_LEGACY = {"book_visit": "BOOK", "reschedule_visit": "RESCHEDULE", "cancel_visit": "CANCEL", "update_contact": "UPDATE"}


@dataclass
class ToolOutcome:
    name: str
    ok: bool
    content: str
    allowed_urls: list = field(default_factory=list)
    prices: list = field(default_factory=list)
    property_ids: list = field(default_factory=list)
    booking_outcome: object = None
    handover: dict = None
    side_effect: bool = False

    def message(self, call_id):
        return {"role": "tool", "tool_call_id": call_id, "name": self.name, "content": self.content[:6000]}


class ToolExecutor:
    def __init__(self, turn):
        self.turn = turn
        self.max_side_effects = 2
        self._side_effects = 0

    @property
    def owner_id(self):
        return self.turn.user.pk

    def run(self, call) -> ToolOutcome:
        if call.name not in NAMES:
            return ToolOutcome(call.name, False, f"Unknown tool {call.name}.")
        handler = getattr(self, f"_t_{call.name}")
        try:
            return handler(call.arguments or {})
        except Exception as exc:
            logger.exception("tool %s failed", call.name)
            return ToolOutcome(call.name, False, f"The tool failed: {type(exc).__name__}. Do not claim it worked.")

    def _resolve_property(self, ref):
        from app.models import Property
        ref = str(ref or "").strip()
        m = PID_RE.match(ref)
        if m:
            return Property.objects.filter(owner_id=self.owner_id, pk=int(m.group(1))).first()
        try:
            return Property.objects.filter(owner_id=self.owner_id, uuid=ref).first()
        except Exception:
            _log.debug("suppressed %s", "error", exc_info=True)
            return None

    def _t_search_properties(self, a):
        filters = {k: a.get(k) for k in ("city", "areas", "property_type", "listing_type", "min_price", "max_price", "bedrooms") if a.get(k) not in (None, "", [])}
        res = HybridRetriever(self.owner_id).retrieve(str(a.get("query") or ""), filters, k=6,
                                                      exclude_ids=())
        if not res.hits:
            return ToolOutcome("search_properties", True, "No listing matches. Offer to adjust budget, area or type.")
        head = "Exact matches:" if res.hits[0].exact else f"No exact match (relaxed: {', '.join(res.relaxed)}). Closest listings:"
        lines = [head] + [h.line() for h in res.hits]
        return ToolOutcome("search_properties", True, "\n".join(lines),
                           allowed_urls=[public_link(h.property) for h in res.hits],
                           prices=[float(h.property.price) for h in res.hits],
                           property_ids=[h.property.pk for h in res.hits])

    def _t_get_property_details(self, a):
        p = self._resolve_property(a.get("property_id"))
        if p is None:
            return ToolOutcome("get_property_details", False, "No listing with that ID in this inventory.")
        extra = []
        if p.amenities:
            extra.append("Amenities: " + p.amenities.replace("\n", ", "))
        if p.floor:
            extra.append(f"Floor: {p.floor}")
        if p.frontage_ft:
            extra.append(f"Frontage: {p.frontage_ft} ft")
        photos = p.photo_urls()[:3]
        text = prompt_line(p, desc_chars=900) + ("\n" + "\n".join(extra) if extra else "")
        return ToolOutcome("get_property_details", True, text, allowed_urls=[public_link(p)] + photos,
                           prices=[float(p.price)], property_ids=[p.pk])

    def _t_check_visit_slots(self, a):
        from django.conf import settings

        from app.bookings import fmt_when, free_slots
        try:
            day = datetime.strptime(str(a.get("date")), "%Y-%m-%d").date()
        except ValueError:
            return ToolOutcome("check_visit_slots", False, "Date must be YYYY-MM-DD.")
        hh, mm = 11, 0
        t = str(a.get("time") or "")
        if re.match(r"^\d{1,2}:\d{2}$", t):
            hh, mm = map(int, t.split(":"))
        near = timezone.make_aware(datetime.combine(day, datetime.min.time().replace(hour=min(hh, 23), minute=mm)),
                                   timezone.get_default_timezone())
        slots = free_slots(self.turn.user, near, settings.BOOKING_DEFAULT_MINUTES, count=4)
        if not slots:
            return ToolOutcome("check_visit_slots", True, "No free slots in the next 4 days from that date. Ask for another day.")
        return ToolOutcome("check_visit_slots", True, "Free slots: " + "; ".join(fmt_when(s) for s in slots))

    def _legacy(self, name, a):
        from app.bookings import apply_actions
        if self.turn.conversation is None:
            return ToolOutcome(name, False, "Booking is not possible in the test chat. Say you would book it in a real chat.")
        if self._side_effects >= self.max_side_effects:
            return ToolOutcome(name, False, "Too many actions in one reply. Ask the customer to confirm first.")
        data = dict(a)
        ref = data.pop("property_id", None)
        if ref:
            p = self._resolve_property(ref)
            if p is not None:
                data["property_id"] = str(p.uuid)
                data.setdefault("property", p.title)
        self._side_effects += 1
        outcomes = apply_actions(self.turn.conversation, [{"type": TOOL_TO_LEGACY[name], "data": data}])
        if not outcomes:
            return ToolOutcome(name, False, "Not saved: no channel owner.", side_effect=True)
        o = outcomes[0]
        if o.ok:
            from app.bookings import fmt_when
            when = fmt_when(o.booking.start_at) if getattr(o, "booking", None) else ""
            msg = {"book_visit": f"Saved. Visit booked for {when}.", "reschedule_visit": f"Saved. Visit moved to {when}.",
                   "cancel_visit": "Saved. The visit is cancelled.", "update_contact": "Saved. Contact details updated."}[name]
            return ToolOutcome(name, True, msg + " You may now confirm this to the customer.", booking_outcome=o, side_effect=True)
        return ToolOutcome(name, False, o.failure_note().replace(" Do not output any [[...]] line in this reply.", ""),
                           booking_outcome=o, side_effect=True)

    def _t_book_visit(self, a):
        return self._legacy("book_visit", a)

    def _t_reschedule_visit(self, a):
        return self._legacy("reschedule_visit", a)

    def _t_cancel_visit(self, a):
        return self._legacy("cancel_visit", a)

    def _t_update_contact(self, a):
        return self._legacy("update_contact", a)

    def _t_find_calculator(self, a):
        from app.calculators import calculator_url, find_calculators, hub_url
        country = self.turn.country
        matches = find_calculators(str(a.get("topic") or ""), limit=2)
        if not matches:
            url = hub_url(country)
            return ToolOutcome("find_calculator", True, f"No exact calculator. Hub link: {url}", allowed_urls=[url])
        urls = [calculator_url(c, country) for c in matches]
        lines = [f"- {c['title']}: {c['summary']} Link: {u}" for c, u in zip(matches, urls)]
        return ToolOutcome("find_calculator", True, "\n".join(lines), allowed_urls=urls)

    def _t_handover_to_agent(self, a):
        reason = str(a.get("reason") or "cant_answer")
        if reason not in ("negotiation", "cant_answer", "upset", "ready"):
            reason = "cant_answer"
        summary = " ".join(str(a.get("summary") or "").split())[:400]
        return ToolOutcome("handover_to_agent", True,
                           "The agent has been alerted. Tell the customer warmly that you passed this to the agent, who will reply here personally soon. Do not promise a time.",
                           handover={"reason": reason, "summary": summary}, side_effect=True)


def legacy_booking_tags_to_calls(text):
    from ..toolparse import parse_tool_calls
    return parse_tool_calls(text, NAMES)


def dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)


def window_ok(dt) -> bool:
    return dt > timezone.now() - timedelta(minutes=5)
