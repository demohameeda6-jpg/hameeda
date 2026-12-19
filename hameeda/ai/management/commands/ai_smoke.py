import logging
import time

from django.core.management.base import BaseCommand

from hameeda.ai import config
from hameeda.ai.inference_client import inference
from hameeda.ai.router import router
from hameeda.ai.types import ChatRequest

_log = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Ping every configured model and the inference service, print latency and a sample answer."

    def handle(self, **opts):
        for name, spec in config.models().items():
            req = ChatRequest(messages=[{"role": "system", "content": "Answer in one short sentence."},
                                        {"role": "user", "content": "Say hello to a property buyer in Hindi."}],
                              task="smoke", max_tokens=60, timeout_s=30)
            started = time.perf_counter()
            try:
                r = router.provider(name).chat(req)
                ms = (time.perf_counter() - started) * 1000
                self.stdout.write(self.style.SUCCESS(f"[ok] {name} ({spec.locality}, {spec.model_id}) {ms:.0f}ms: {r.content[:80]!r}"))
            except Exception as exc:
                _log.debug("suppressed %s", "error", exc_info=True)
                self.stdout.write(self.style.ERROR(f"[fail] {name}: {exc}"))
        started = time.perf_counter()
        vecs, model = inference.embed(["3 BHK flat in Mohali", "३ बीएचके फ्लैट मोहाली"], "passage")
        sim = float(vecs[0] @ vecs[1])
        self.stdout.write(f"embeddings via {model}: dim={vecs.shape[1]} cross-lingual similarity={sim:.3f} "
                          f"({(time.perf_counter() - started) * 1000:.0f}ms)")
        scores = inference.rerank("plot under 50 lakh", ["Residential plot 200 sq yd, 45 lakh", "Office space for rent"])
        self.stdout.write(f"rerank scores: {[round(s, 3) for s in scores]}")
