from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from hameeda.ai import config
from hameeda.ai.eval.runner import check_case, load
from hameeda.ai.models import EvalRun
from hameeda.ai.pipeline.context import AIReplyError
from hameeda.ai.service import generate


class Command(BaseCommand):
    help = "Run the golden conversation set through the full reply pipeline (dry run, no messages sent)."

    def add_arguments(self, parser):
        parser.add_argument("username", help="agent account whose inventory and settings are used")
        parser.add_argument("--dataset", default=None)
        parser.add_argument("--no-judge", action="store_true")
        parser.add_argument("--fail-under", type=float, default=0.0)

    def handle(self, username, dataset, no_judge, fail_under, **opts):
        user = get_user_model().objects.filter(username=username).first()
        if not user:
            raise CommandError("no such user")
        cases = load(dataset)
        results, passed = {}, 0
        for case in cases:
            try:
                res = generate(case["history"], user, platform=case.get("platform", "whatsapp"), dry_run=True)
                fails, grade = check_case(case, res.text, res, judge=not no_judge)
            except AIReplyError as exc:
                res, fails, grade = None, [f"pipeline error: {exc}"], None
            ok = not fails
            passed += ok
            results[case["name"]] = {"ok": ok, "fails": fails, "reply": getattr(res, "text", ""), "grade": grade,
                                     "timings": getattr(res, "timings", {})}
            mark = self.style.SUCCESS("PASS") if ok else self.style.ERROR("FAIL")
            self.stdout.write(f"{mark} {case['name']}" + ("" if ok else f"  -> {'; '.join(fails)}"))
        rate = passed / max(1, len(cases))
        EvalRun.objects.create(name="cli", dataset=dataset or "golden", model_route=config.routes().get("reply", []),
                               results=results, passed=passed, failed=len(cases) - passed)
        self.stdout.write(f"\n{passed}/{len(cases)} passed ({rate:.0%})")
        if rate < fail_under:
            raise CommandError(f"pass rate {rate:.0%} below {fail_under:.0%}")
