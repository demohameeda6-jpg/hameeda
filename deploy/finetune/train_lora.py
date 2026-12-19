import argparse
import json
import os
from pathlib import Path


def parse():
    p = argparse.ArgumentParser(description="QLoRA SFT (+ optional DPO) for the Hameeda reply model.")
    p.add_argument("--data", required=True, help="folder written by `manage.py ai_export_training`")
    p.add_argument("--base", default="Qwen/Qwen3-14B", help="full-precision base; serve the adapter on the same base")
    p.add_argument("--revision", default="main", help="pin a commit hash of the base model for reproducible training")
    p.add_argument("--out", default="/models/lora/hameeda-ft")
    p.add_argument("--epochs", type=float, default=2.0)
    p.add_argument("--lr", type=float, default=1e-4)
    p.add_argument("--rank", type=int, default=16)
    p.add_argument("--alpha", type=int, default=32)
    p.add_argument("--max-len", type=int, default=4096)
    p.add_argument("--batch", type=int, default=2)
    p.add_argument("--grad-accum", type=int, default=8)
    p.add_argument("--dpo", action="store_true", help="run a DPO pass on agent corrections after SFT")
    p.add_argument("--dpo-beta", type=float, default=0.1)
    return p.parse_args()


def load_jsonl(path):
    from datasets import Dataset
    rows = [json.loads(l) for l in Path(path).read_text(encoding="utf-8").splitlines() if l.strip()]
    return Dataset.from_list(rows)


def main():
    args = parse()
    import torch
    from peft import LoraConfig
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
    from trl import SFTConfig, SFTTrainer

    data = Path(args.data)
    manifest = json.loads((data / "manifest.json").read_text())
    if not manifest.get("pii_redacted"):
        raise SystemExit("refusing to train on data that was not PII-redacted")
    tok = AutoTokenizer.from_pretrained(args.base, revision=args.revision)
    tok.pad_token = tok.pad_token or tok.eos_token
    bnb = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_use_double_quant=True,
                             bnb_4bit_compute_dtype=torch.bfloat16)
    model = AutoModelForCausalLM.from_pretrained(args.base, revision=args.revision, quantization_config=bnb, torch_dtype=torch.bfloat16,
                                                 attn_implementation="sdpa", device_map="auto")
    lora = LoraConfig(r=args.rank, lora_alpha=args.alpha, lora_dropout=0.05, bias="none", task_type="CAUSAL_LM",
                      target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"])
    train = load_jsonl(data / "sft_train.jsonl")
    evals = load_jsonl(data / "sft_eval.jsonl") if (data / "sft_eval.jsonl").stat().st_size else None
    cfg = SFTConfig(output_dir=args.out + "-sft", num_train_epochs=args.epochs, learning_rate=args.lr,
                    per_device_train_batch_size=args.batch, gradient_accumulation_steps=args.grad_accum,
                    lr_scheduler_type="cosine", warmup_ratio=0.03, logging_steps=10, save_strategy="epoch",
                    eval_strategy="epoch" if evals is not None else "no", bf16=True, max_length=args.max_len,
                    assistant_only_loss=True, gradient_checkpointing=True, report_to="none")
    trainer = SFTTrainer(model=model, args=cfg, train_dataset=train, eval_dataset=evals, peft_config=lora, processing_class=tok)
    trainer.train()
    trainer.save_model(args.out + "-sft")
    final_dir = args.out + "-sft"
    if args.dpo and (data / "dpo.jsonl").stat().st_size:
        from trl import DPOConfig, DPOTrainer
        dpo_data = load_jsonl(data / "dpo.jsonl").map(lambda r: {"prompt": r["prompt"],
                                                                  "chosen": [{"role": "assistant", "content": r["chosen"]}],
                                                                  "rejected": [{"role": "assistant", "content": r["rejected"]}]})
        dcfg = DPOConfig(output_dir=args.out + "-dpo", beta=args.dpo_beta, learning_rate=args.lr / 10, num_train_epochs=1,
                         per_device_train_batch_size=1, gradient_accumulation_steps=args.grad_accum, bf16=True,
                         gradient_checkpointing=True, report_to="none")
        dtrainer = DPOTrainer(model=trainer.model, args=dcfg, train_dataset=dpo_data, processing_class=tok)
        dtrainer.train()
        dtrainer.save_model(args.out + "-dpo")
        final_dir = args.out + "-dpo"
    os.makedirs(args.out, exist_ok=True)
    for f in Path(final_dir).iterdir():
        if f.name.startswith("adapter_") or f.name in ("tokenizer.json", "tokenizer_config.json", "special_tokens_map.json"):
            (Path(args.out) / f.name).write_bytes(f.read_bytes())
    (Path(args.out) / "hameeda_training.json").write_text(json.dumps({"base": args.base, "revision": args.revision, "data": manifest, "dpo": args.dpo}, indent=2))
    print(f"adapter ready in {args.out}. Serve with: vllm serve {args.base} --enable-lora --lora-modules hameeda-ft={args.out}")


if __name__ == "__main__":
    main()
