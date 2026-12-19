import json
import sys
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from celery.schedules import crontab
from kombu import Exchange, Queue

from .env import env, env_bool, env_int, env_list, load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

TESTING = "test" in sys.argv[1:2] or "pytest" in sys.modules or env_bool("TESTING", False)
DEBUG = env_bool("DEBUG", False)
ENVIRONMENT = env("ENVIRONMENT", "development" if DEBUG else "production")

SECRET_KEY = env("SECRET_KEY", "")
if not SECRET_KEY:
    if not (DEBUG or TESTING):
        raise RuntimeError("SECRET_KEY is missing (required when DEBUG=false)")
    SECRET_KEY = "dev-only-insecure-key-change-me"
SECRET_KEY_FALLBACKS = env_list("SECRET_KEY_FALLBACKS", [])

ALLOWED_HOSTS = env_list("ALLOWED_HOSTS", ["*"] if DEBUG or TESTING else [])
if not (DEBUG or TESTING) and (not ALLOWED_HOSTS or "*" in ALLOWED_HOSTS):
    raise RuntimeError("ALLOWED_HOSTS must list your domains in production")
SITE_URL = env("SITE_URL", "http://127.0.0.1:8000").rstrip("/")
ADMIN_PATH = env("ADMIN_PATH", "admin/").strip("/") + "/"

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "hameeda.core.apps.CoreConfig",
    "app.apps.AppConfig",
    "hameeda.ai.apps.AIConfig",
    "hameeda.channels.apps.ChannelsConfig",
    "hameeda.billing.apps.BillingConfig",
    "hameeda.engage.apps.EngageConfig",
]

MIDDLEWARE = [
    "hameeda.core.middleware.RequestIdMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "hameeda.core.middleware.SecurityHeadersMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "hameeda.core.middleware.AuthRateLimitMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "hameeda.core.middleware.TenantMiddleware",
    "app.middleware.CountryLocaleMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "backend.urls"
TEST_RUNNER = "hameeda.testing.NoNetworkRunner"
WSGI_APPLICATION = "backend.wsgi.application"
ASGI_APPLICATION = "backend.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "app.context_processors.locale",
                "app.context_processors.agent_badges",
            ],
        },
    },
]


def _database(url: str):
    if not url:
        return {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3", "OPTIONS": {"timeout": 30}}
    p = urlparse(url)
    q = {k: v[0] for k, v in parse_qs(p.query).items()}
    engine = {"postgres": "postgresql", "postgresql": "postgresql", "pgsql": "postgresql"}.get(p.scheme, p.scheme)
    cfg = {
        "ENGINE": f"django.db.backends.{engine}",
        "NAME": unquote(p.path.lstrip("/")),
        "USER": unquote(p.username or ""),
        "PASSWORD": unquote(p.password or ""),
        "HOST": p.hostname or "",
        "PORT": str(p.port or ""),
        "CONN_MAX_AGE": env_int("DB_CONN_MAX_AGE", 60),
        "CONN_HEALTH_CHECKS": True,
        "OPTIONS": {},
    }
    if engine == "postgresql":
        cfg["OPTIONS"] = {"sslmode": q.get("sslmode", "prefer"), "connect_timeout": 5,
                          "options": f"-c statement_timeout={env_int('DB_STATEMENT_TIMEOUT_MS', 15000)}"}
    return cfg


DATABASES = {"default": _database(env("DATABASE_URL", ""))}
if env("DATABASE_REPLICA_URL", ""):
    DATABASES["replica"] = _database(env("DATABASE_REPLICA_URL"))

REDIS_URL = env("REDIS_URL", "redis://127.0.0.1:6379/0")
REDIS_CACHE_URL = env("REDIS_CACHE_URL", "") or REDIS_URL.rsplit("/", 1)[0] + "/1"
REDIS_FAKE = TESTING or env_bool("REDIS_FAKE", False)

if TESTING:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
else:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": REDIS_CACHE_URL,
                          "TIMEOUT": 300, "KEY_PREFIX": "hmd"}}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.ScryptPasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher",
]

LANGUAGE_CODE = "en"
LANGUAGES = [("en", "English"), ("hi", "हिन्दी"), ("pa", "ਪੰਜਾਬੀ"), ("ar", "العربية")]
LOCALE_PATHS = [BASE_DIR / "locale"]
TIME_ZONE = env("TIME_ZONE", "Asia/Kolkata")
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": env("DEFAULT_FILE_STORAGE", "django.core.files.storage.FileSystemStorage")},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage" if not (DEBUG or TESTING)
                    else "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
MEDIA_URL = "/media/"
MEDIA_ROOT = Path(env("MEDIA_ROOT", "")) if env("MEDIA_ROOT", "") else BASE_DIR / "media"
MAX_IMAGE_MB = env_int("MAX_IMAGE_MB", 5)
MAX_PROPERTY_IMAGES = env_int("MAX_PROPERTY_IMAGES", 10)
DATA_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024
DATA_UPLOAD_MAX_NUMBER_FIELDS = 2000

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LOGIN_URL = "login_with_password"
LOGIN_REDIRECT_URL = "dashboard"
LOGOUT_REDIRECT_URL = "login_with_password"

SESSION_COOKIE_AGE = 60 * 60 * 24 * 7
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_ENGINE = "django.contrib.sessions.backends.cached_db" if not TESTING else "django.contrib.sessions.backends.db"
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = False
CSRF_TRUSTED_ORIGINS = sorted(set(env_list("CSRF_TRUSTED_ORIGINS", []) + ([SITE_URL] if SITE_URL.startswith("http") else [])
                                  + (["http://localhost", "http://127.0.0.1"] if DEBUG else [])))
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
if not (DEBUG or TESTING):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", True)
    SECURE_REDIRECT_EXEMPT = [r"^healthz$", r"^readyz$"]
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = env_int("SECURE_HSTS_SECONDS", 31536000)
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = env_bool("SECURE_HSTS_PRELOAD", False)
TRUSTED_PROXY_COUNT = env_int("TRUSTED_PROXY_COUNT", 1)

CONTENT_SECURITY_POLICY = env(
    "CONTENT_SECURITY_POLICY",
    "default-src 'self'; script-src 'self' 'unsafe-inline' https://connect.facebook.net https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdn.jsdelivr.net; font-src 'self' https://fonts.gstatic.com data:; "
    "img-src 'self' data: https:; connect-src 'self' https://graph.facebook.com https://www.facebook.com; "
    "frame-src https://www.facebook.com https://web.facebook.com; frame-ancestors 'none'; base-uri 'self'; form-action 'self' https://www.facebook.com https://accounts.google.com",
)
CSP_REPORT_ONLY = env_bool("CSP_REPORT_ONLY", True)

FIELD_ENCRYPTION_KEYS = env_list("FIELD_ENCRYPTION_KEYS", [])
if not (DEBUG or TESTING) and not FIELD_ENCRYPTION_KEYS:
    raise RuntimeError("FIELD_ENCRYPTION_KEYS is required in production (python -c \"import secrets,base64;print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())\")")
METRICS_TOKEN = env("METRICS_TOKEN", "")

GOOGLE_CLIENT_ID = env("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET = env("GOOGLE_CLIENT_SECRET", "")
GOOGLE_CLIENT_SECRET_FILE = env("GOOGLE_CLIENT_SECRET_FILE", "")
GOOGLE_REDIRECT_URI = env("GOOGLE_REDIRECT_URI", "") or f"{SITE_URL}/gmail/callback/"
GOOGLE_SCOPES = ["https://www.googleapis.com/auth/gmail.modify", "https://www.googleapis.com/auth/gmail.send"]
GOOGLE_CALENDAR_SCOPES = ["https://www.googleapis.com/auth/calendar.events"]
GMAIL_POLL_SECONDS = env_int("GMAIL_POLL_SECONDS", 60)
GMAIL_PUBSUB_TOPIC = env("GMAIL_PUBSUB_TOPIC", "")
GMAIL_PUSH_AUDIENCE = env("GMAIL_PUSH_AUDIENCE", "")
GMAIL_PUSH_SERVICE_ACCOUNT = env("GMAIL_PUSH_SERVICE_ACCOUNT", "")

BOOKING_OPEN_HOUR = env_int("BOOKING_OPEN_HOUR", 9)
BOOKING_CLOSE_HOUR = env_int("BOOKING_CLOSE_HOUR", 20)
BOOKING_DEFAULT_MINUTES = env_int("BOOKING_DEFAULT_MINUTES", 30)

META_APP_ID = env("META_APP_ID", "")
META_APP_SECRET = env("META_APP_SECRET", "")
META_VERIFY_TOKEN = env("META_VERIFY_TOKEN", "")
META_GRAPH_VERSION = env("META_GRAPH_VERSION", "v24.0")
META_REDIRECT_URI = env("META_REDIRECT_URI", "") or f"{SITE_URL}/instagram/callback/"
META_VERIFY_SIGNATURE = env_bool("META_VERIFY_SIGNATURE", True) or not DEBUG
META_SCOPES = ["instagram_basic", "instagram_manage_messages", "pages_show_list", "pages_read_engagement", "pages_manage_metadata"]

WHATSAPP_APP_ID = env("WHATSAPP_APP_ID", "") or META_APP_ID
WHATSAPP_APP_SECRET = env("WHATSAPP_APP_SECRET", "") or META_APP_SECRET
WHATSAPP_CONFIG_ID = env("WHATSAPP_CONFIG_ID", "")
WHATSAPP_VERIFY_TOKEN = env("WHATSAPP_VERIFY_TOKEN", "") or META_VERIFY_TOKEN
WHATSAPP_GRAPH_VERSION = env("WHATSAPP_GRAPH_VERSION", "") or META_GRAPH_VERSION
WHATSAPP_ACCESS_TOKEN = env("WHATSAPP_ACCESS_TOKEN", "")
WHATSAPP_REGISTRATION_PIN = env("WHATSAPP_REGISTRATION_PIN", "")
WHATSAPP_COEXISTENCE = env_bool("WHATSAPP_COEXISTENCE", True)
WHATSAPP_HUMAN_TAKEOVER_MINUTES = env_int("WHATSAPP_HUMAN_TAKEOVER_MINUTES", 30)
WHATSAPP_QUOTE_REPLIES = env_bool("WHATSAPP_QUOTE_REPLIES", False)
WHATSAPP_ALERT_TEMPLATE = env("WHATSAPP_ALERT_TEMPLATE", "")
WHATSAPP_ALERT_TEMPLATE_LANG = env("WHATSAPP_ALERT_TEMPLATE_LANG", "en")
REPLY_DEBOUNCE_SECONDS = {"whatsapp": env_int("DEBOUNCE_WHATSAPP", 4), "instagram": env_int("DEBOUNCE_INSTAGRAM", 4), "email": 0}

AI_ENABLED = env_bool("AI_ENABLED", True)
AI_DEFAULT_PRIVACY = env("AI_DEFAULT_PRIVACY", "local_only")
INFERENCE_URL = env("INFERENCE_URL", "")
INFERENCE_TOKEN = env("INFERENCE_TOKEN", "")
EMBED_MODEL = env("EMBED_MODEL", "BAAI/bge-m3")
VLLM_API_KEY = env("VLLM_API_KEY", "")
AI_TOKENIZER = env("AI_TOKENIZER", "")
OPENROUTER_API_KEY = env("OPENROUTER_API_KEY", "")
OPENROUTER_MODEL = env("OPENROUTER_MODEL", "openai/gpt-4o-mini")
LOCAL_CPU_REVISION = env("LOCAL_CPU_REVISION", "main")
AI_MODELS = {
    "local-chat": {"base_url": env("VLLM_CHAT_URL", "http://vllm-chat:8000/v1"), "model_id": env("VLLM_CHAT_MODEL", "Qwen/Qwen3-14B-AWQ"),
                   "enabled": env_bool("VLLM_CHAT_ENABLED", True)},
    "local-small": {"base_url": env("VLLM_SMALL_URL", "http://vllm-small:8000/v1"), "model_id": env("VLLM_SMALL_MODEL", "Qwen/Qwen3-4B-AWQ"),
                    "enabled": env_bool("VLLM_SMALL_ENABLED", True)},
    "local-cpu": {"model_id": env("LOCAL_CPU_MODEL", "Qwen/Qwen3-0.6B"), "enabled": env_bool("LOCAL_CPU_ENABLED", False)},
    "cloud-fallback": {"model_id": OPENROUTER_MODEL, "base_url": env("CLOUD_LLM_URL", "https://openrouter.ai/api/v1"),
                       "enabled": env_bool("CLOUD_FALLBACK_ENABLED", False)},
    "local-vision": {"base_url": env("VLLM_VISION_URL", "http://vllm-vision:8000/v1"),
                     "model_id": env("VLLM_VISION_MODEL", "Qwen/Qwen2.5-VL-7B-Instruct-AWQ"),
                     "enabled": env_bool("VLLM_VISION_ENABLED", True)},
}
AI_MODELS.update(json.loads(env("AI_MODELS_JSON", "{}") or "{}"))
AI_ROUTES = json.loads(env("AI_ROUTES_JSON", "{}") or "{}")
AI_TOOLS_ENABLED = env_bool("AI_TOOLS_ENABLED", True)
AI_REPLY_TEMPERATURE = float(env("AI_REPLY_TEMPERATURE", "0.45"))
AI_MAX_PROMPT_TOKENS = env_int("AI_MAX_PROMPT_TOKENS", 12000)
AI_INVENTORY_K = env_int("AI_INVENTORY_K", 8)
AI_HISTORY_LIMIT = env_int("AI_HISTORY_LIMIT", 40)
AI_RECORD_INVOCATIONS = env_bool("AI_RECORD_INVOCATIONS", True)
AI_RECORD_TRACES = env_bool("AI_RECORD_TRACES", True)
AI_CLOUD_FALLBACK_FREE = env_bool("AI_CLOUD_FALLBACK_FREE", True)
INTERNAL_SERVICE_HOSTS = env_list("INTERNAL_SERVICE_HOSTS", ["vllm-chat", "vllm-small", "vllm-vision", "inference", "localhost", "127.0.0.1"])
EGRESS_ALLOWLIST = env_list("EGRESS_ALLOWLIST", [
    "graph.facebook.com", "openrouter.ai", "api.openai.com", "googleapis.com", "google.com", "api.razorpay.com",
    "lookaside.fbsbx.com", "scontent.whatsapp.net", "fbcdn.net", "cdninstagram.com", "lookaside.facebook.com",
])
MEDIA_UNDERSTANDING = env_bool("MEDIA_UNDERSTANDING", True)
AI_LORA_ADAPTER = env("AI_LORA_ADAPTER", "")
AI_LORA_BASE_URL = env("AI_LORA_BASE_URL", "")
AI_LORA_TASKS = tuple(env_list("AI_LORA_TASKS", ["reply", "followup"]))
AI_REPLIES_PER_CONVERSATION_HOUR = env_int("AI_REPLIES_PER_CONVERSATION_HOUR", 40)
AI_REPLIES_PER_CONVERSATION_DAY = env_int("AI_REPLIES_PER_CONVERSATION_DAY", 150)
BULK_IMPORT_ALERT_MAX_ROWS = env_int("BULK_IMPORT_ALERT_MAX_ROWS", 50)
BULK_PHOTO_INDEX_MAX = env_int("BULK_PHOTO_INDEX_MAX", 2000)
VOICE_MAX_SECONDS = env_int("VOICE_MAX_SECONDS", 180)
QUIET_HOURS = (0, 0) if TESTING else (env_int("QUIET_HOUR_START", 21), env_int("QUIET_HOUR_END", 9))

BILLING_ENFORCE = env_bool("BILLING_ENFORCE", False)
RAZORPAY_KEY_ID = env("RAZORPAY_KEY_ID", "")
RAZORPAY_KEY_SECRET = env("RAZORPAY_KEY_SECRET", "")
RAZORPAY_WEBHOOK_SECRET = env("RAZORPAY_WEBHOOK_SECRET", "")

EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend" if TESTING else "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = env("EMAIL_HOST", "smtp.gmail.com")
EMAIL_PORT = env_int("EMAIL_PORT", 465)
EMAIL_USE_SSL = env_bool("EMAIL_USE_SSL", True)
EMAIL_HOST_USER = env("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", "")
EMAIL_TIMEOUT = 15
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", "") or EMAIL_HOST_USER or "no-reply@localhost"
SERVER_EMAIL = DEFAULT_FROM_EMAIL

REST_FRAMEWORK = {
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.LimitOffsetPagination",
    "PAGE_SIZE": 50,
    "UNAUTHENTICATED_USER": None,
    "EXCEPTION_HANDLER": "rest_framework.views.exception_handler",
}

CELERY_BROKER_URL = env("CELERY_BROKER_URL", "") or REDIS_URL
CELERY_RESULT_BACKEND = env("CELERY_RESULT_BACKEND", "") or REDIS_URL
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = TIME_ZONE
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_WORKER_HIJACK_ROOT_LOGGER = False
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_TASK_TIME_LIMIT = 300
CELERY_TASK_SOFT_TIME_LIMIT = 270
CELERY_RESULT_EXPIRES = 3600
CELERY_TASK_ALWAYS_EAGER = TESTING
CELERY_TASK_EAGER_PROPAGATES = TESTING
CELERY_BROKER_TRANSPORT_OPTIONS = {"visibility_timeout": 3600, "queue_order_strategy": "priority", "priority_steps": list(range(10))}
CELERY_TASK_DEFAULT_QUEUE = "default"
CELERY_TASK_QUEUES = tuple(Queue(q, Exchange(q), routing_key=q, queue_arguments={"x-max-priority": 10})
                           for q in ("default", "webhooks", "ai", "outbound", "ai_batch", "scheduled", "maintenance", "celery"))
CELERY_TASK_ROUTES = {
    "hch.process_webhook_event": {"queue": "webhooks"},
    "hch.gmail_sync_*": {"queue": "webhooks"},
    "hch.reply_turn": {"queue": "ai"},
    "hch.dispatch_outbound": {"queue": "outbound"},
    "hai.*": {"queue": "ai_batch"},
    "heng.*": {"queue": "scheduled"},
    "hch.process_media": {"queue": "ai"},
    "hch.handle_instagram_comment": {"queue": "ai"},
    "app.tasks_followup.*": {"queue": "scheduled"},
    "app.agent_alerts.*": {"queue": "scheduled"},
    "app.tasks.*": {"queue": "default"},
    "app.tasks_whatsapp.*": {"queue": "default"},
    "hch.sweep_outbox": {"queue": "maintenance"},
    "hch.purge_*": {"queue": "maintenance"},
}
CELERY_BEAT_SCHEDULE_FILENAME = str(BASE_DIR / "var" / "celerybeat-schedule")

DAILY_SUMMARY_HOUR = env_int("DAILY_SUMMARY_HOUR", 20)
DAILY_SUMMARY_MINUTE = env_int("DAILY_SUMMARY_MINUTE", 0)
LISTING_CHECK_WEEKDAY = env("LISTING_CHECK_WEEKDAY", "mon")
LISTING_CHECK_HOUR = env_int("LISTING_CHECK_HOUR", 10)

CELERY_BEAT_SCHEDULE = {
    "gmail-poll": {"task": "hch.gmail_poll_all", "schedule": float(GMAIL_POLL_SECONDS)},
    "gmail-renew-watches": {"task": "hch.gmail_renew_watches", "schedule": crontab(minute=17, hour="*/6")},
    "send-followups": {"task": "app.tasks_followup.send_scheduled_followups", "schedule": float(env_int("FOLLOWUP_POLL_SECONDS", 60))},
    "daily-agent-summary": {"task": "app.agent_alerts.send_daily_summaries", "schedule": crontab(hour=DAILY_SUMMARY_HOUR, minute=DAILY_SUMMARY_MINUTE)},
    "weekly-listing-check": {"task": "app.agent_alerts.send_weekly_listing_checks", "schedule": crontab(day_of_week=LISTING_CHECK_WEEKDAY, hour=LISTING_CHECK_HOUR, minute=0)},
    "outbox-sweep": {"task": "hch.sweep_outbox", "schedule": 60.0},
    "cadences": {"task": "heng.run_due", "schedule": 60.0},
    "webhook-replay": {"task": "hch.replay_failed_webhooks", "schedule": 300.0},
    "webhook-purge": {"task": "hch.purge_webhooks", "schedule": crontab(hour=3, minute=11)},
    "wa-templates": {"task": "hch.sync_whatsapp_templates", "schedule": crontab(minute=41, hour="*/4")},
    "queue-depths": {"task": "hch.queue_depths", "schedule": 30.0},
    "ai-train-intent": {"task": "hai.train_intent", "schedule": crontab(hour=2, minute=23, day_of_week="sun")},
    "ai-train-lead": {"task": "hai.train_lead", "schedule": crontab(hour=2, minute=53, day_of_week="sun")},
    "ai-purge-telemetry": {"task": "hai.purge_telemetry", "schedule": crontab(hour=4, minute=7)},
}

LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)
(BASE_DIR / "var").mkdir(exist_ok=True)
LOG_LEVEL = env("LOG_LEVEL", "INFO").upper()
LOG_JSON = env_bool("LOG_JSON", not DEBUG)
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "context": {"()": "hameeda.core.observability.ContextFilter"},
        "scrub": {"()": "hameeda.core.observability.ScrubFilter"},
    },
    "formatters": {
        "std": {"format": "%(asctime)s %(levelname)-7s [%(name)s] [%(request_id)s] %(message)s"},
        "json": {"()": "hameeda.core.observability.JsonFormatter"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "json" if LOG_JSON else "std", "filters": ["context", "scrub"]},
        "file": {"class": "logging.handlers.RotatingFileHandler", "filename": str(LOG_DIR / "app.log"), "maxBytes": 10 * 1024 * 1024,
                 "backupCount": 5, "formatter": "json" if LOG_JSON else "std", "encoding": "utf-8", "filters": ["context", "scrub"]},
    },
    "root": {"handlers": ["console"] + ([] if TESTING else ["file"]), "level": "WARNING" if TESTING else LOG_LEVEL},
    "loggers": {
        "django.db.backends": {"level": "WARNING"},
        "urllib3": {"level": "WARNING"},
        "googleapiclient.discovery_cache": {"level": "ERROR"},
        "celery.utils.functional": {"level": "WARNING"},
    },
}
