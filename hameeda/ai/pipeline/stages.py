import json
import logging
from concurrent.futures import ThreadPoolExecutor

from django.conf import settings

from app import handover as ho

from .. import config, tokens
from ..guardrails import input_guard, output_guard
from ..memory import history as hist
from ..memory import profile as prof
from ..memory import summarizer
from ..nlu import language as lang
from ..nlu import sentiment as senti
from ..nlu import slots as slot_mod
from ..nlu.intent import classifier
from ..prompts import persona, system
from ..rag.documents import prompt_line, public_link
from ..rag.retriever import HybridRetriever, catalogue_summary, known_cities
from ..router import RoutingContext, router
from ..tools import specs
from ..tools.executor import ToolExecutor
from ..types import AllProvidersFailed, ChatRequest
from .context import AIReplyError

_log = logging.getLogger(__name__)

logger = logging.getLogger(__name__)

_pool = ThreadPoolExecutor(max_workers=getattr(settings, "AI_PIPELINE_THREADS", 8), thread_name_prefix="nlu")


class Stage:
    name = "stage"
    critical = False

    def run(self, t):
        raise NotImplementedError


class Prepare(Stage):
    name = "prepare"
    critical = True

    def run(self, t):
        t.history = persona.clean_history(t.raw_history, t.agent)
        if not t.history or t.history[-1]["role"] != "user":
            raise AIReplyError("history must end with a customer message")
        t.latest = t.history[-1]["content"]
        t.first_reply = not any(m["role"] == "assistant" for m in t.history)
        t.intro = persona.intro_line(t.agent, t.user)
        t.multilingual_off = not getattr(t.agent, "multilingual", True)
        profile = getattr(t.user, "profile", None)
        t.country = getattr(profile, "country", None) or "in"
        t.currency = "AED" if t.country == "dxb" else "INR"
        if t.org is None:
            from hameeda.core.tenancy import org_for_user
            try:
                t.org = org_for_user(t.user)
            except Exception:
                _log.debug("suppressed %s", "error", exc_info=True)
                t.org = None
        t.routing = RoutingContext(org=t.org, user_id=t.user.pk, conversation_id=t.conversation_id)


class InputGuard(Stage):
    name = "input_guard"
    critical = True

    def run(self, t):
        v = input_guard.inspect(t.latest)
        t.input_verdict = v
        if v.flags:
            t.event("input", v.flags)
        if v.text != t.latest:
            t.history[-1] = {"role": "user", "content": v.text}
            t.latest = v.text
        if v.blocked:
            t.short_circuit, t.skip_reply, t.outcome = True, True, "blocked_input"


class Understand(Stage):
    name = "understand"

    def run(self, t):
        user_turns = [m["content"] for m in t.history if m["role"] == "user"]
        prev_lang = ""
        if t.conversation is not None:
            from ..models import CustomerProfile
            prev_lang = CustomerProfile.objects.filter(conversation=t.conversation).values_list("language", flat=True).first() or ""
        hint = t.history[-2]["content"][:200] if len(t.history) >= 2 else ""
        f_lang = _pool.submit(lang.conversation_language, user_turns, prev_lang.split("-")[0])
        f_int = _pool.submit(classifier.classify, t.latest, hint)
        f_sent = _pool.submit(senti.conversation_sentiment, user_turns)
        from ..guardrails import model_guard
        f_guard = _pool.submit(model_guard.inspect_input, t.latest)
        try:
            t.language = f_lang.result(timeout=6)
        except Exception:
            _log.debug("suppressed %s", "error", exc_info=True)
            t.language = lang.heuristic(t.latest)
        t.language_label = t.language.label if t.language.code != "und" else "the customer's language"
        if t.multilingual_off:
            t.language_label = "English"
        try:
            t.intent = f_int.result(timeout=6)
        except Exception:
            logger.warning("intent classification failed", exc_info=True)
            t.intent = None
        try:
            t.sentiment = f_sent.result(timeout=6)
        except Exception:
            _log.debug("suppressed %s", "error", exc_info=True)
            t.sentiment = 0.0
        try:
            t.model_guard = f_guard.result(timeout=8) or {}
        except Exception:
            logger.warning("guard model call failed", exc_info=True)
            t.model_guard = {}
        if t.model_guard.get("injection", 0) >= model_guard.INJECTION_THRESHOLD:
            t.event("input", ["injection_model"])
            if t.input_verdict is not None and "injection" not in t.input_verdict.flags:
                t.input_verdict.flags.append("injection")
        action, reply = model_guard.decide_input(t.model_guard, getattr(t.language, "code", "en"), t.country)
        if action:
            t.event("safety", {"action": action, "categories": t.model_guard.get("categories")})
            t.safety_block = reply
            if action == "care" and t.conversation is not None and not t.dry_run:
                ho.open_handover(t.conversation, "upset", summary="Customer message suggests distress or self-harm. Please reach out personally now.",
                                 trigger=t.latest)


class ShortCircuit(Stage):
    name = "short_circuit"
    critical = True

    def run(self, t):
        from .. import consent
        label = getattr(t.intent, "label", "")
        conf = getattr(t.intent, "confidence", 0.0)
        lang = getattr(t.language, "code", "en")
        decision = consent.detect(t.latest, t.intent)
        t.consent = decision
        if decision.is_opt_out:
            if t.conversation is not None and not t.dry_run:
                consent.apply(t.conversation, decision)
            t.reply = consent.reply_for("opt_out", lang)
            t.outcome = "opted_out"
            t.short_circuit = True
            t.event("consent", {"kind": "opt_out", "method": decision.method, "confidence": decision.confidence})
            return
        if decision.is_opt_in:
            if t.conversation is not None and not t.dry_run:
                consent.apply(t.conversation, decision)
            t.event("consent", {"kind": "opt_in", "method": decision.method})
            if len(t.latest.split()) <= 4:
                t.reply = consent.reply_for("opt_in", lang)
                t.outcome = "opted_in"
                t.short_circuit = True
                return
        if t.conversation is not None and consent.is_opted_out(t.conversation):
            t.opted_out = True
        if t.safety_block:
            t.reply = t.safety_block
            t.outcome = "safety_block"
            t.short_circuit = True
            return
        if label == "spam" and conf >= 0.85 and "spam" in (t.input_verdict.flags if t.input_verdict else []):
            t.short_circuit, t.skip_reply, t.outcome = True, True, "spam"
            return
        if ho.is_human_request(t.latest):
            if t.conversation is not None and not t.dry_run:
                h = ho.open_handover(t.conversation, "human", trigger=t.latest)
                if h:
                    t.handovers_opened.append(("human", h.pk))
            t.reply = persona.finalize(ho.human_request_reply(t.agent, t.user), t.agent, t.platform, t.first_reply, t.intro)
            t.outcome = "handover_human"
            t.short_circuit = True


class Memory(Stage):
    name = "memory"

    def run(self, t):
        cities = known_cities(t.user.pk)
        use_llm = getattr(t.intent, "label", "property_search") not in ("thanks_bye", "greeting", "smalltalk", "off_topic")
        t.slots = slot_mod.extract(t.history, cities, t.currency, t.routing, use_llm=use_llm)
        if t.conversation is not None and not t.dry_run:
            t.profile = prof.update(t.conversation, slots=t.slots, intent=getattr(t.intent, "label", None),
                                    language=t.language, sentiment=t.sentiment, country=t.country)
            t.summary = summarizer.current(t.conversation)
            try:
                from .. import crm
                crm.link(t.conversation, t.profile)
                t.stage = crm.update_stage(t.conversation, t.profile, getattr(t.intent, "label", ""))
                t.cross_channel = crm.cross_channel_memory(t.conversation)
            except Exception:
                logger.warning("contact linking failed", exc_info=True)
        bits = []
        s = t.slots
        if s.name:
            bits.append(f"name {s.name}")
        if s.max_price or s.min_price:
            rng = f"{int(s.min_price):,}-" if s.min_price else "up to "
            bits.append(f"budget {rng}{int(s.max_price):,}" if s.max_price else f"budget from {int(s.min_price):,}")
        if s.city or s.areas:
            bits.append("area " + ", ".join([x for x in [s.city] + list(s.areas) if x]))
        if s.property_type:
            bits.append(s.property_type)
        if s.bedrooms is not None:
            bits.append("studio" if s.bedrooms == 0 else f"{s.bedrooms} bedrooms")
        if s.listing_type:
            bits.append(f"to {'rent' if s.listing_type == 'rent' else 'buy'}")
        if s.purpose:
            bits.append(s.purpose.replace("_", " "))
        if s.timeline:
            bits.append(f"timeline {s.timeline}")
        t.profile_text = "; ".join(bits)


class Retrieve(Stage):
    name = "retrieve"

    def run(self, t):
        from app.models import Property
        label = getattr(t.intent, "label", "property_search")
        filters = t.slots.as_filters() if t.slots else {}
        shared_ids = list(getattr(t.profile, "shared_property_ids", []) or [])[:5]
        if t.conversation is not None:
            from ..media import recent_media_matches
            pinned = recent_media_matches(t.conversation)
            if pinned:
                t.pinned_ids = pinned
        if label in ("property_search", "property_question", "booking_request", "ready_to_buy", "price_negotiation",
                     "greeting", "contact_share") or not shared_ids:
            query = t.latest if label in ("property_search", "property_question") else " ".join(
                [m["content"] for m in t.history if m["role"] == "user"][-3:])
            t.retrieval = HybridRetriever(t.user.pk).retrieve(query[:600], filters, k=getattr(settings, "AI_INVENTORY_K", 8),
                                                              exclude_ids=shared_ids)
        if shared_ids:
            shared = Property.objects.filter(pk__in=shared_ids, owner_id=t.user.pk)
            t.shared_lines = [prompt_line(p, desc_chars=80) for p in shared]
            for p in shared:
                t.context_props[p.pk] = p
                t.allowed_urls.add(public_link(p))
                t.inventory_prices.append(float(p.price))
        if t.conversation is not None:
            from ..geo import nearest, recent_location
            loc = recent_location(t.conversation)
            if loc is not None:
                near = nearest(t.user.pk, loc.latitude, loc.longitude, filters=filters)
                if near:
                    t.pinned_ids = [p.pk for p, _ in near] + [i for i in t.pinned_ids if i not in {p.pk for p, _ in near}]
                    t.location_note = "Distance from the location the customer shared: " + "; ".join(f"{p.title} {d} km" for p, d in near)
                else:
                    t.location_note = "The customer shared a location; no listing with saved coordinates is within 15 km."
        if t.pinned_ids:
            from ..rag.retriever import Hit
            pinned = list(Property.objects.filter(pk__in=t.pinned_ids, owner_id=t.user.pk))
            if t.retrieval is None:
                from ..rag.retriever import RetrievalResult
                t.retrieval = RetrievalResult([], filters, [], 0, "")
            have = {h.property.pk for h in t.retrieval.hits}
            t.retrieval.hits = [Hit(p, 1.0, ["photo_match"], True) for p in pinned if p.pk not in have] + t.retrieval.hits
        if t.retrieval:
            for h in t.retrieval.hits:
                t.context_props[h.property.pk] = h.property
                t.allowed_urls.add(public_link(h.property))
                t.allowed_urls.update(h.property.photo_urls()[:3])
                t.inventory_prices.append(float(h.property.price))
        t.catalogue = catalogue_summary(t.user.pk)
        try:
            from app.calculators import chat_context
            t.calculator_block = chat_context(t.history, t.country)
            for line in t.calculator_block.splitlines():
                if "Link:" in line or "http" in line:
                    for u in output_guard.URL_RE.findall(line):
                        t.allowed_urls.add(u)
        except Exception:
            logger.warning("calculator context unavailable", exc_info=True)
        if getattr(t.agent, "calendar_url", ""):
            t.allowed_urls.add(t.agent.calendar_url)
        t.allowed_urls.add(settings.SITE_URL.rstrip("/"))


class Compose(Stage):
    name = "compose"
    critical = True

    def run(self, t):
        sys_prompt = system.build(t)
        route = config.routes().get("reply") or []
        window = min((config.spec(n).context_window for n in route if n in config.models()), default=16000)
        budget = max(1500, min(window, getattr(settings, "AI_MAX_PROMPT_TOKENS", 12000)) - tokens.estimate(sys_prompt) - 1200)
        packed = hist.pack(t.history, budget, summary=t.summary)
        t.messages = [{"role": "system", "content": sys_prompt}] + hist.wrap_customer(packed) + [
            {"role": "system", "content": system.final_reminder(t)}]
        t.tools = specs.ALL if getattr(settings, "AI_TOOLS_ENABLED", True) else None


class Generate(Stage):
    name = "generate"
    critical = True
    MAX_ROUNDS = 3

    def run(self, t):
        executor = ToolExecutor(t)
        messages = list(t.messages)
        max_tokens = 700 if getattr(t.agent, "response_length", "concise") != "detailed" else 1000
        result = None
        for round_no in range(self.MAX_ROUNDS + 1):
            tools = t.tools if round_no < self.MAX_ROUNDS else None
            req = ChatRequest(messages=messages, task="reply", temperature=getattr(settings, "AI_REPLY_TEMPERATURE", 0.45),
                              max_tokens=max_tokens, tools=tools, timeout_s=45)
            try:
                result = router.chat(req, t.routing)
            except AllProvidersFailed as exc:
                raise AIReplyError(str(exc)) from exc
            t.models_used.append(result.provider)
            if not result.tool_calls:
                break
            messages.append({"role": "assistant", "content": result.content or "",
                             "tool_calls": [c.to_message() for c in result.tool_calls]})
            round_effects = []
            for call in result.tool_calls[:4]:
                if t.dry_run and call.name in specs.SIDE_EFFECT_TOOLS and call.name != "handover_to_agent":
                    out_msg = {"role": "tool", "tool_call_id": call.id, "name": call.name,
                               "content": "Test chat: not saved. Say you would book it in a real chat."}
                    messages.append(out_msg)
                    round_effects.append(True)
                    continue
                outcome = executor.run(call)
                round_effects.append(outcome.side_effect and outcome.ok)
                t.tool_outcomes.append((call, outcome))
                t.allowed_urls.update(outcome.allowed_urls)
                t.inventory_prices.extend(outcome.prices)
                t.shared_ids.extend(outcome.property_ids)
                if outcome.property_ids:
                    from app.models import Property as _P
                    for p in _P.objects.filter(pk__in=outcome.property_ids, owner_id=t.user.pk):
                        t.context_props[p.pk] = p
                if outcome.booking_outcome is not None:
                    t.booking_outcomes.append(outcome.booking_outcome)
                if outcome.handover:
                    t.handover_tags.append(outcome.handover)
                messages.append(outcome.message(call.id))
            if (result.content or "").strip() and round_effects and all(round_effects):
                break
        t.result = result
        t.messages = messages
        t.draft = (result.content or "").strip()
        if not t.draft:
            raise AIReplyError("model returned an empty reply")


class OutputGuard(Stage):
    name = "output_guard"
    critical = True

    def _limit(self, t):
        return persona.LENGTHS.get(getattr(t.agent, "response_length", "concise"), persona.LENGTHS["concise"])[1] + 250

    def run(self, t):
        from ..toolparse import parse_tool_calls
        t.draft, _leftover = parse_tool_calls(t.draft)
        booking_claim_ok = any(o.ok for o in t.booking_outcomes) or (t.dry_run and any(
            c.name in ("book_visit", "reschedule_visit", "cancel_visit") for c, _ in t.tool_outcomes))
        ctx_texts = [m["content"] for m in t.history if m["role"] == "user"]
        v = output_guard.check(t.draft, t.allowed_urls, t.inventory_prices, self._limit(t),
                               booking_claim_allowed=booking_claim_ok, context_texts=ctx_texts)
        if v.repaired:
            t.event("output_repaired", v.repaired)
        from ..guardrails import facts, model_guard
        fr = facts.check(v.text, list(t.context_props.values()))
        if not fr.ok:
            t.event("fact_check", fr.issues)
            v.issues += ["Wrong listing detail: " + i for i in fr.issues]
            v.must_regenerate = True
        if not v.must_regenerate:
            nli_issues = model_guard.verify_claims(v.text, list(t.context_props.values()))
            if nli_issues:
                t.event("nli_check", nli_issues)
                v.issues += nli_issues
                v.must_regenerate = True
        if not v.must_regenerate:
            unsafe = model_guard.inspect_reply(t.latest, v.text)
            if unsafe:
                t.event("reply_safety", unsafe)
                v.issues.append(unsafe)
                v.must_regenerate = True
        if v.must_regenerate:
            t.event("output_regenerate", v.issues)
            req = ChatRequest(messages=t.messages + [{"role": "assistant", "content": t.draft},
                                                     {"role": "system", "content": v.feedback()}],
                              task="reply_repair", temperature=0.2, max_tokens=700, timeout_s=35)
            try:
                retry = router.chat(req, t.routing)
                t.models_used.append(retry.provider)
                v2 = output_guard.check(retry.content, t.allowed_urls, t.inventory_prices, self._limit(t),
                                        booking_claim_allowed=booking_claim_ok, context_texts=ctx_texts)
                if v2 is not None and not v2.must_regenerate:
                    fr2 = facts.check(v2.text, list(t.context_props.values()))
                    if not fr2.ok:
                        v2.must_regenerate = True
                        v2.issues += fr2.issues
            except AllProvidersFailed:
                v2 = None
            if v2 is None or v2.must_regenerate:
                t.event("output_fallback", (v2.issues if v2 else ["repair failed"]))
                who = ho.agent_first_name(t.agent, t.user) or "the agent"
                t.draft = (f"Let me double-check that for you. I've passed your question to {who}, "
                           f"who will reply here personally soon.")
                t.handover_tags.append({"reason": "negotiation" if v.must_handover else "cant_answer",
                                        "summary": "Assistant reply failed safety checks: " + "; ".join(v.issues)[:300]})
                t.outcome = "fallback_handover"
                return
            v = v2
            if v.must_handover or (v2 and v2.must_handover):
                t.handover_tags.append({"reason": "negotiation", "summary": ""})
        t.draft = v.text


class Finalize(Stage):
    name = "finalize"
    critical = True

    def run(self, t):
        t.reply = persona.finalize(t.draft, t.agent, t.platform, t.first_reply, t.intro)
        if not t.reply:
            raise AIReplyError("reply empty after finalize")
        t.outcome = t.outcome or "replied"
        if t.conversation is None or t.dry_run:
            return
        tag = t.handover_tags[0] if t.handover_tags else None
        for reason, summary in ho.handovers_for_reply(t.latest, tag, t.draft, t.booking_outcomes, t.started_at):
            h = ho.open_handover(t.conversation, reason, summary=summary, trigger=t.latest)
            if h:
                t.handovers_opened.append((reason, h.pk))


class Post(Stage):
    name = "post"

    def run(self, t):
        if t.conversation is None or t.dry_run:
            return
        mentioned = [h.property.pk for h in (t.retrieval.hits if t.retrieval else []) if public_link(h.property) in t.reply]
        ids = list(dict.fromkeys(t.shared_ids + mentioned))
        t.card_ids = list(dict.fromkeys(mentioned + [i for i in t.shared_ids if i in t.context_props]))[:3]
        if ids:
            prof.update(t.conversation, shared_ids=ids)
        try:
            from .. import crm
            p = t.profile or prof.get(t.conversation)
            p.refresh_from_db()
            t.stage = crm.update_stage(t.conversation, p, getattr(t.intent, "label", ""))
            crm.learn_active_hours(t.conversation, p)
        except Exception:
            logger.debug("stage update failed", exc_info=True)
        try:
            from ..tasks import after_turn
            after_turn.delay(t.conversation.pk)
        except Exception:
            logger.debug("after_turn not queued", exc_info=True)


DEFAULT_STAGES = (Prepare(), InputGuard(), Understand(), ShortCircuit(), Memory(), Retrieve(), Compose(), Generate(),
                  OutputGuard(), Finalize(), Post())


def describe(t) -> dict:
    return {
        "intent": getattr(t.intent, "label", ""),
        "intent_conf": round(getattr(t.intent, "confidence", 0.0), 3),
        "language": getattr(t.language, "code", ""),
        "slots": t.slots.as_filters() if t.slots else {},
        "retrieved": t.retrieval.ids if t.retrieval else [],
        "tools": [c.name for c, _ in t.tool_outcomes],
        "guard": t.guard_events,
        "models": t.models_used,
    }


def dumps(obj):
    return json.dumps(obj, ensure_ascii=False, default=str)
