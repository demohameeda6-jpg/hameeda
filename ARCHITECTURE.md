# Hameeda platform architecture

## Request flow

```
Meta / Gmail ──► nginx ──► web (Django)            fast-ack: verify signature, store WebhookEvent (encrypted), 200 in ~20 ms
                               │
                               ▼  queue: webhooks
                     process_webhook_event ──► channel pipeline (whatsapp | instagram | email)
                               │                 save inbound, cancel follow-ups, media download, echoes, delivery receipts
                               ▼  debounce 4 s (bursts → one reply)
                     queue: ai ──► reply_turn ──► ReplyPipeline (hameeda/ai/pipeline)
                               │
                               ▼  transactional outbox
                     queue: outbound ──► dispatch_outbound ──► channel adapter ──► Meta / Gmail
                                         rate limit per account, 24 h window check, retries with backoff, split long text
```

## Reply pipeline stages

| Stage | What it does | On failure |
|---|---|---|
| Prepare | clean history, first reply?, org + routing context | abort |
| InputGuard | prompt-injection patterns (incl. base64), control chars, flood/spam, neutralise `[[` and role tokens | abort |
| Understand | language (fastText + script/Hinglish rules), intent (local embeddings + trained head), sentiment, prompt-injection classifier and Qwen3Guard safety check, in parallel | degrade |
| ShortCircuit | opt-out / opt-in (see Consent), unsafe input (self-harm → helpline reply + handover; violent, illegal, sexual or jailbreak → polite redirect), spam, "talk to a human" → fixed reply + handover, no LLM call | abort |
| Memory | slot extraction (rules + small LLM, JSON schema), customer profile, rolling summary | degrade |
| Retrieve | hybrid search: structured filters with step-wise relaxation, BM25, vector (pgvector HNSW), RRF fusion, cross-encoder rerank, MMR | degrade |
| Compose | sectioned system prompt, token-budgeted history, customer text wrapped in `<customer_message>` | abort |
| Generate | hybrid router, native tool calling (search, details, slots, book, reschedule, cancel, contact, calculator, handover), up to 3 rounds | abort |
| OutputGuard | links must come from inventory/tools, prices must match listings, no discount promises, no false "booked", no prompt leaks, markdown flattened; facts checker against the listing; each factual sentence checked against its listing with the NLI model (contradiction ≥ 0.85 → rewrite); reply safety check with Qwen3Guard; one repair round, then safe handover | abort |
| Finalize | intro on first reply, signature, handovers (tool + keyword + gap + visit booked) | abort |
| Post | shared listings, lead scoring + summary in the background | degrade |

Every turn writes a `TurnTrace` (stages, timings, intent, retrieved IDs, tool calls, guard events).

## Models (all self-hosted; cloud is off by default)

| Role | Default | Served by |
|---|---|---|
| Replies + tool calling | Qwen/Qwen3-14B-AWQ (thinking off) | vLLM, `--tool-call-parser hermes --reasoning-parser qwen3` |
| Extraction, summaries, follow-ups, lead judge | Qwen/Qwen3-4B-AWQ | vLLM |
| Embeddings (multilingual, 1024-d) | BAAI/bge-m3 | inference service |
| Reranking | BAAI/bge-reranker-v2-m3 | inference service |
| Language ID | fastText LID (facebook/fasttext-language-identification) | inference service |
| Sentiment | cardiffnlp/twitter-xlm-roberta-base-sentiment | inference service |
| PII NER | Davlan/xlm-roberta-base-ner-hrl | inference service |
| Customer photos, listing photo tags | Qwen/Qwen2.5-VL-7B-Instruct-AWQ | vLLM (`vllm-vision`) |
| Voice notes | faster-whisper large-v3-turbo (VAD, Hindi/Punjabi/Arabic/English) | inference service |
| Photo matching (customer photo → your listing) | google/siglip-base-patch16-256-multilingual | inference service |
| Opt-out detection, claim verification | MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7 | inference service |
| Prompt-injection classifier | protectai/deberta-v3-base-prompt-injection-v2 | inference service |
| Input and reply safety | Qwen/Qwen3Guard-Gen-0.6B | inference service |
| Your own fine-tuned reply model (optional) | LoRA adapter on Qwen3-14B, see Fine-tuning | vLLM `--enable-lora` |
| Intent head, lead scorer | scikit-learn, trained weekly on your own data | in-process |
| CPU fallback (optional) | Qwen/Qwen3-0.6B via transformers | in the worker |
| Cloud fallback | disabled unless `CLOUD_FALLBACK_ENABLED=true` and the workspace privacy is `hybrid` | external |

Routing per task lives in `hameeda/ai/config.py` and can be overridden with `AI_ROUTES_JSON`. Each model has its own
circuit breaker; an org with `ai_settings.privacy = "local_only"` never reaches a cloud model. Cloud tokens are metered
per org and capped by plan.

If the inference service is down, embeddings fall back to a deterministic hashing embedder and reranking to cosine
similarity, so replies keep flowing with lower retrieval quality.

## Consent (opt-out / opt-in)

`hameeda/ai/consent.py` is the only place that changes consent. Detection runs in order and stops at the first hit:
multilingual rules (English, Hinglish, Hindi, Punjabi, Arabic, Urdu), then the NLI model (entailment ≥ 0.88 for
"the writer does not want any more messages"), then the trained intent head (≥ 0.92, never the prototype fallback).
Messages that mention a property, budget or visit are not treated as opt-outs unless they say unsubscribe/opt out.
An opt-out cancels queued follow-ups, cadences and queued AI messages, and every change is written to `ConsentEvent`
and the audit log. Customers who opted out still get answers to their own messages (with a "reply START" note), but
nothing proactive. "START" and its translations opt back in; agents can change consent from the admin or
`POST /api/v1/conversations/{id}/consent/`.

## Flood protection

Each conversation gets at most `AI_REPLIES_PER_CONVERSATION_HOUR` (40) and `AI_REPLIES_PER_CONVERSATION_DAY` (150)
AI replies. Past that, replies stop for the window and the agent gets one handover alert per day, so a bot or a looping
auto-responder cannot burn GPU time or the plan's reply quota.

## Fine-tuning on your own conversations

1. `python manage.py ai_export_training --out var/finetune` writes `sft_train.jsonl`, `sft_eval.jsonl` and `dpo.jsonl`.
   Training pairs come from AI replies the customer engaged with (no agent takeover, no complaint, reply within 48h,
   passed the output guard) and from agents' own replies; DPO pairs come from agent corrections. Phone numbers, emails,
   Aadhaar, PAN, Emirates ID, cards and IBANs are redacted, and opted-out customers are excluded.
2. `python deploy/finetune/train_lora.py --data var/finetune --base Qwen/Qwen3-14B --dpo` (QLoRA, one 24–48 GB GPU).
   It refuses data whose manifest is not marked as redacted.
3. Serve: add `--enable-lora --lora-modules hameeda-ft=/models/lora/hameeda-ft` to `vllm-chat` (use the full-precision
   base the adapter was trained on), set `AI_LORA_ADAPTER=hameeda-ft`. The router puts `local-ft` first for
   `AI_LORA_TASKS` (reply, follow-up) and keeps the base model as fallback.
4. Gate the rollout with `python manage.py ai_eval` (21 golden cases incl. consent and fact cases) and
   `python manage.py ai_benchmark --inference` (p50/p90/p99 latency, tokens/s, errors under concurrency).

## Security

* OAuth tokens, page tokens, app passwords: AES-256-GCM at rest with key rotation (`rotate_encryption_keys`).
* Webhook payloads stored encrypted; inbound media never served publicly.
* Meta HMAC signature always checked outside DEBUG; Gmail push verified with Google-signed OIDC JWT.
* Egress allowlist + private-IP block for outbound HTTP (SSRF); access tokens sent in headers, not query strings.
* Redis sliding-window rate limits on OTP, login and API; per-org API throttling.
* Organizations, roles (owner/admin/agent/viewer), scoped API keys (PBKDF2-hashed, shown once).
* Hash-chained audit log (`verify_chain` detects edits).
* PII scrubbed from logs (emails, phones, Aadhaar, PAN, tokens); JSON logs with request IDs.
* HSTS, CSP, COOP, nosniff, DENY framing; secure cookies; scrypt password hashing; min length 10.
* Containers non-root, read-only root FS, all capabilities dropped; Kubernetes network policies deny by default.

## Queues and workers

| Queue | Work | Pool |
|---|---|---|
| webhooks | webhook processing, Gmail sync | prefork |
| ai | reply turns (I/O-bound on vLLM) | threads, KEDA-scaled on queue length |
| outbound | sending | threads, KEDA-scaled |
| ai_batch | embeddings, lead scoring, summaries, training | prefork |
| scheduled / maintenance | follow-ups, digests, outbox sweep, webhook replay, purges | prefork |

## Operations

```
python manage.py migrate && python manage.py seed_plans
python manage.py ai_index            # embed all listings
python manage.py ai_smoke            # ping every model + inference service
python manage.py ai_eval <username>  # golden conversations through the full pipeline (dry run)
python manage.py ai_train all        # retrain intent head + lead scorer from your data
python manage.py create_api_key <username> --scopes "properties:*,conversations:read"
python manage.py rotate_encryption_keys
```

Health: `/healthz` (liveness), `/readyz` (DB, Redis, inference, models, breakers), `/metrics` (Bearer `METRICS_TOKEN`).
Alerts: `deploy/monitoring/alerts.yaml`.


## Advanced channel features

**Voice notes and photos (WhatsApp + Instagram).** Media is downloaded in a worker, its real type is checked from the bytes
(declared type must agree), then: audio → local Whisper transcript (unclear audio is flagged so Hameeda confirms details);
image → local vision model description + readable text + feature tags, and SigLIP matching against your own listing photos.
A matched listing is pinned first in the inventory. Inbound media is never served publicly.

**Listing cards.** When a reply links listings, WhatsApp gets an interactive card per listing (photo header, facts,
"Book a visit" / "More like this" buttons) and Instagram gets a carousel. Button taps come back as clear sentences
("I'd like to book a visit to …"); payloads that point at another agent's listing are ignored.

**Location.** A shared WhatsApp location finds the nearest listings that have coordinates (bounding box + haversine)
and gives Hameeda the distances.

**Instagram comments → DM.** Comments are classified locally (intent model + rules, spam filtered). Interested
commenters get one private reply per post, written from the post caption and matching listings, plus an optional public
"sent you a DM" reply. Per-account hourly cap, duplicate-proof, keyword rules with fixed templates when you want them.
Story mentions and story replies are answered. `python manage.py ig_ice_breakers` sets the tap-to-start questions.
Subscribe the Instagram webhook to the `comments` field.

## Smarter conversations

* **One customer across channels.** Phone and email (hashed with a keyed blind index) link WhatsApp, Instagram and email
  chats into one contact; Hameeda sees what was discussed elsewhere and does not ask again.
* **Journey stage.** new → discovery → shortlisting → visit scheduled → visited → negotiating → closing (or dormant/lost),
  recomputed every turn; each stage changes how Hameeda behaves.
* **Fact checker.** Every reply is checked against the listing it mentions: bedrooms, area, bathrooms, parking, floor and
  amenity claims (with negation handling). A wrong detail forces a rewrite, then a safe handover.
* **Next best action.** For hot, negotiating and post-visit leads the agent gets up to three suggested actions with
  ready-to-send messages.

## Follow-ups

* The existing planner still writes the first in-window follow-up and visit reminders.
* A cadence engine then re-engages quiet leads (default +26 h, +4 d, +10 d): fresh new listings that match, then a last
  check-in. It stops when the customer replies, opts out, books, negotiates, or the agent takes over.
* Outside WhatsApp's 24 h window it uses an approved template (purpose `followup`), or skips; Instagram is never messaged
  outside its window by the AI.
* Quiet hours (default 21:00–09:00) and per-customer send-time learning from when they usually write.
* New-listing alerts: when you add a listing, matching active leads (city/area, type, budget, bedrooms) get one alert,
  at most one every three days per person.
