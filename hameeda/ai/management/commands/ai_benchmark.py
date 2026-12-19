import statistics
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from django.core.management.base import BaseCommand, CommandError

from hameeda.ai import config
from hameeda.ai.inference_client import inference
from hameeda.ai.router import router
from hameeda.ai.types import ChatRequest

PROMPTS = [
    "Looking for a 3bhk in Mohali under 1 crore, ready to move.",
    "mujhe kharar mein 2bhk chahiye rent pe, 15k tak",
    "Is the corner plot in Aerocity still available? What is the price per sq yd?",
    "Can I visit the villa this Saturday around 11?",
    "أبحث عن شقة بغرفتين في دبي مارينا للإيجار",
    "What documents do I need to book a flat?",
]
SYSTEM = "You are a concise real-estate assistant. Reply in the customer's language in at most three sentences."


def pct(values, p):
    if not values:
        return 0.0
    values = sorted(values)
    k = max(0, min(len(values) - 1, round(p / 100 * (len(values) - 1))))
    return values[k]


class Command(BaseCommand):
    help = "Load-test the self-hosted models: latency percentiles, tokens/s and error rate under concurrency."

    def add_arguments(self, parser):
        parser.add_argument("--model", action="append", help="model names from AI_MODELS (default: all local chat models)")
        parser.add_argument("--requests", type=int, default=48)
        parser.add_argument("--concurrency", type=int, default=8)
        parser.add_argument("--max-tokens", type=int, default=160)
        parser.add_argument("--inference", action="store_true", help="also benchmark embed, rerank, nli and guard")
        parser.add_argument("--json", action="store_true")

    def _one(self, name, i, max_tokens):
        req = ChatRequest(messages=[{"role": "system", "content": SYSTEM},
                                    {"role": "user", "content": PROMPTS[i % len(PROMPTS)]}],
                          task="benchmark", temperature=0.3, max_tokens=max_tokens, timeout_s=90, seed=i)
        t0 = time.perf_counter()
        r = router.provider(name).chat(req)
        return (time.perf_counter() - t0) * 1000, r.usage.completion_tokens or max(1, len(r.content) // 4)

    def bench_model(self, name, n, conc, max_tokens):
        lat, toks, errors = [], 0, 0
        t0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=conc) as pool:
            futs = [pool.submit(self._one, name, i, max_tokens) for i in range(n)]
            for f in as_completed(futs):
                try:
                    ms, t = f.result()
                    lat.append(ms)
                    toks += t
                except Exception:
                    errors += 1
        wall = time.perf_counter() - t0
        return {"model": name, "requests": n, "concurrency": conc, "errors": errors,
                "p50_ms": round(pct(lat, 50)), "p90_ms": round(pct(lat, 90)), "p99_ms": round(pct(lat, 99)),
                "mean_ms": round(statistics.mean(lat)) if lat else 0, "req_per_s": round(len(lat) / wall, 2),
                "out_tokens_per_s": round(toks / wall, 1)}

    def bench_inference(self, n):
        out = {}
        jobs = {
            "embed": lambda: inference.embed(PROMPTS, "query"),
            "rerank": lambda: inference.rerank(PROMPTS[0], PROMPTS[1:]),
            "nli": lambda: inference.nli([(PROMPTS[0], "The customer wants to buy a flat.")] * 4),
            "guard": lambda: inference.guard(PROMPTS[2], checks=("injection", "safety")),
        }
        for name, fn in jobs.items():
            lat, errors = [], 0
            for _ in range(n):
                t0 = time.perf_counter()
                try:
                    res = fn()
                    if res is None:
                        errors += 1
                        continue
                    lat.append((time.perf_counter() - t0) * 1000)
                except Exception:
                    errors += 1
            out[name] = {"p50_ms": round(pct(lat, 50), 1), "p90_ms": round(pct(lat, 90), 1), "errors": errors}
        return out

    def handle(self, model, requests, concurrency, max_tokens, inference, json, **opts):
        models = config.models()
        names = model or [n for n, s in models.items() if s.locality == "local" and "vision" not in n]
        unknown = [n for n in names if n not in models]
        if unknown:
            raise CommandError(f"unknown models: {unknown}; known: {sorted(models)}")
        report = {"models": [self.bench_model(n, requests, concurrency, max_tokens) for n in names]}
        if inference:
            report["inference"] = self.bench_inference(max(5, requests // 4))
        if json:
            import json as _json
            self.stdout.write(_json.dumps(report, indent=2))
            return
        for r in report["models"]:
            line = (f"{r['model']:<14} p50 {r['p50_ms']}ms  p90 {r['p90_ms']}ms  p99 {r['p99_ms']}ms  "
                    f"{r['req_per_s']} req/s  {r['out_tokens_per_s']} tok/s  errors {r['errors']}/{r['requests']}")
            self.stdout.write(self.style.SUCCESS(line) if not r["errors"] else self.style.WARNING(line))
        for name, r in report.get("inference", {}).items():
            self.stdout.write(f"{name:<8} p50 {r['p50_ms']}ms  p90 {r['p90_ms']}ms  errors {r['errors']}")
