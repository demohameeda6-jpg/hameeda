import logging
import time

from django.conf import settings

from hameeda.core.observability import metrics, span

from .context import AIReplyError, ReplyResult, TurnContext
from .stages import DEFAULT_STAGES

logger = logging.getLogger(__name__)


class ReplyPipeline:
    def __init__(self, stages=DEFAULT_STAGES):
        self.stages = stages

    def run(self, t: TurnContext) -> ReplyResult:
        total_started = time.perf_counter()
        channel = t.platform or "test"
        with span("pipeline.turn", channel=channel, conversation=t.conversation_id):
            for stage in self.stages:
                if t.short_circuit and stage.name not in ("post",):
                    continue
                started = time.perf_counter()
                try:
                    with span(f"stage.{stage.name}"):
                        stage.run(t)
                except AIReplyError:
                    metrics.pipeline_outcomes.labels(channel, f"error_{stage.name}").inc()
                    self._trace(t, f"error_{stage.name}", total_started)
                    raise
                except Exception as exc:
                    elapsed = time.perf_counter() - started
                    t.timings[stage.name] = round(elapsed * 1000, 1)
                    if stage.critical:
                        metrics.pipeline_outcomes.labels(channel, f"error_{stage.name}").inc()
                        logger.exception("critical stage %s failed", stage.name)
                        self._trace(t, f"error_{stage.name}", total_started)
                        raise AIReplyError(f"{stage.name} failed: {exc}") from exc
                    logger.warning("stage %s degraded: %s", stage.name, exc, exc_info=settings.DEBUG)
                    t.event("stage_degraded", stage.name)
                    continue
                elapsed = time.perf_counter() - started
                t.timings[stage.name] = round(elapsed * 1000, 1)
                metrics.pipeline_seconds.labels(stage.name, channel).observe(elapsed)
        outcome = t.outcome or ("skipped" if t.skip_reply else "replied")
        metrics.pipeline_outcomes.labels(channel, outcome).inc()
        self._trace(t, outcome, total_started)
        return ReplyResult(
            text=t.reply, outcome=outcome, intent=getattr(t.intent, "label", ""), language=getattr(t.language, "code", ""),
            handovers=t.handovers_opened, retrieved_ids=t.retrieval.ids if t.retrieval else [],
            tool_calls=[{"name": c.name, "ok": o.ok} for c, o in t.tool_outcomes], timings=dict(t.timings),
            models=list(t.models_used), skip=t.skip_reply, card_ids=list(t.card_ids), stage=t.stage,
        )

    def _trace(self, t, outcome, started):
        if t.conversation is None or t.dry_run or not getattr(settings, "AI_RECORD_TRACES", True):
            return
        try:
            from ..models import TurnTrace
            TurnTrace.objects.create(
                conversation_id=t.conversation.pk, org_id=getattr(t.org, "pk", None), channel=t.platform or "test",
                outcome=outcome[:24], intent=getattr(t.intent, "label", "")[:32], language=getattr(t.language, "code", "")[:12],
                retrieved_ids=t.retrieval.ids if t.retrieval else [],
                tool_calls=[{"name": c.name, "args": c.arguments, "ok": o.ok} for c, o in t.tool_outcomes],
                guard_events=t.guard_events[:20], stages=t.timings,
                total_ms=round((time.perf_counter() - started) * 1000, 1),
            )
        except Exception:
            logger.debug("trace write failed", exc_info=True)


pipeline = ReplyPipeline()
