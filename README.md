# Hameeda

AI assistant platform for real-estate agents: answers WhatsApp, Instagram and Gmail leads with self-hosted models,
books visits, hands over to the agent, follows up, and scores leads. See `ARCHITECTURE.md` for the design.

## Local development (no GPU)

```
pip install -r requirements-dev.txt
cp .env.example .env          # set DEBUG=true, leave DATABASE_URL empty for SQLite
python manage.py migrate
python manage.py seed_plans
python run.py                 # web + worker (all queues) + beat
```

Without vLLM, set `CLOUD_FALLBACK_ENABLED=true` with an `OPENROUTER_API_KEY`, or `LOCAL_CPU_ENABLED=true`
(installs `requirements-local-models.txt`) to run a small model on CPU. Without the inference service, retrieval uses a
built-in hashing embedder.

## Production (GPU)

```
cd deploy
docker compose up -d --build     # postgres+pgvector, redis, web, 4 worker pools, beat, inference, 2x vLLM, nginx
docker compose exec web python manage.py ai_index
docker compose exec web python manage.py ai_smoke
```

Kubernetes manifests: `deploy/k8s/` (GPU node pools, KEDA autoscaling, network policies, external secrets).

### GPU sizing

Approximate memory for the default models (weights + runtime, before KV cache):

| Model | Role | VRAM |
|---|---|---|
| Qwen3-14B-AWQ (vLLM) | replies, tool calls | ~10 GB weights, plus KV cache: give it a 48 GB GPU |
| Qwen2.5-VL-7B-Instruct-AWQ (vLLM) | customer photos, listing photo tags | ~7 GB weights, plus image KV cache: a 24 GB GPU |
| Qwen3-4B-AWQ (vLLM) | extraction, summaries, follow-ups | ~3 GB weights, plus KV cache: ~12 GB at 0.50 of an L4 |
| faster-whisper large-v3-turbo (fp16) | voice notes | ~2 GB |
| bge-m3 | embeddings | ~2.5 GB |
| bge-reranker-v2-m3 | reranking | ~2.5 GB |
| SigLIP base multilingual | photo matching | ~1 GB |
| Qwen3Guard-Gen-0.6B | safety | ~1.5 GB |
| deberta-v3 prompt-injection, mDeBERTa NLI, XLM-R sentiment + NER | guards, verification | ~3 GB together |

**docker-compose (default, 3 GPUs).** GPU 0 (48 GB, L40S/A6000): `vllm-chat` at 0.90. GPU 1 (24 GB, L4): `vllm-vision`
at 0.90. GPU 2 (24 GB, L4): `vllm-small` at 0.50 plus the `inference` service (~12.5 GB for all its models). Change
`GPU_CHAT`, `GPU_VISION`, `GPU_SHARED` in `.env` to map them to your device numbers. Do not put the vision model on the
shared GPU: the three together need more than 24 GB.

**Kubernetes (default, 1 x L40S + 3 x L4).** Each of `vllm-chat`, `vllm-vision`, `vllm-small` and `inference` gets its own
GPU, so every server can use 0.90 and scale independently.

**One 80 GB GPU (A100/H100).** Set `GPU_CHAT=GPU_VISION=GPU_SHARED=0` and utilisations to chat 0.45, vision 0.22,
small 0.13; the inference service uses the remaining ~15 GB. Fine for a pilot; split across GPUs for production traffic.

**No vision GPU?** Set `VLLM_VISION_ENABLED=false`: photos are still matched against your listing photos with SigLIP,
only the free-text description is skipped.

Webhook URLs are unchanged (`/webhooks/whatsapp`, `/webhooks/instagram`); `/hooks/v2/...` aliases also exist.
Gmail push: `/hooks/v2/gmail/`.

## Repository size

`app/assets/walkthrough/` (36 MB, served at `/walkthrough/` by `app/walkthrough.py`) and `app/static/video/` (29 MB, a copy
that no template uses) hold the walkthrough videos. Both are kept. For a smaller repository, track `*.mp4` with Git LFS
or move the files to object storage behind the CDN and change the `<source>` in `app/templates/auth/index.html`.

## Tests

```
python manage.py test app hameeda
cd inference && INFERENCE_FAKE=1 python -m pytest -q tests
```
