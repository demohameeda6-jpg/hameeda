from django.core.management.base import BaseCommand

from hameeda.ai.finetune.dataset import build, write


class Command(BaseCommand):
    help = "Export PII-redacted fine-tuning data (SFT from good replies and agent replies, DPO from agent corrections)."

    def add_arguments(self, parser):
        parser.add_argument("--out", default="var/finetune")
        parser.add_argument("--owner", type=int, action="append", help="limit to these user ids")
        parser.add_argument("--days", type=int, default=180)
        parser.add_argument("--max", type=int, default=50000)

    def handle(self, out, owner, days, max, **opts):
        sft, dpo, stats = build(owner_ids=owner, since_days=days, max_examples=max)
        manifest = write(out, sft, dpo)
        self.stdout.write(f"conversations scanned: {stats.conversations}")
        self.stdout.write(f"skipped: {stats.skipped}")
        self.stdout.write(self.style.SUCCESS(f"written to {out}: {manifest['counts']}"))
        if manifest["counts"]["sft_train.jsonl"] < 500:
            self.stdout.write(self.style.WARNING("Fewer than 500 training examples: collect more data before fine-tuning."))
