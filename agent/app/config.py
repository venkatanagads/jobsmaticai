"""
JobsmaticAI — Master Configuration
=====================================
ALL deployment and tier decisions live here.
No other file changes for any transition below.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
FREE TIER → PAID TIER  (one variable each)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  AI_PROVIDER:         "ollama"   → "anthropic" | "openai"
  DB_BACKEND:          "sqlite"   → "postgres"
  CACHE_BACKEND:       "memory"   → "redis"
  EMAIL_PROVIDER:      "log"      → "resend" | "smtp"
  STORAGE_BACKEND:     "local"    → "s3" | "supabase"
  KEYCHAIN_BACKEND:    "file"     → "os_keychain"
  SCHEDULER_MODE:      "local"    → "celery"
  RATE_LIMIT_BACKEND:  "memory"   → "redis"
  ADMIN_AUTH_MODE:     "header"   → "jwt"

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
LOCAL LAPTOP → CLOUD VM  (one variable)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  DEPLOYMENT_MODE:     "local"    → "cloud"

  Auto-derives on cloud:
    AGENT_HOST      → 0.0.0.0   (all interfaces, behind nginx)
    MTLS_ENABLED    → False     (reverse proxy handles TLS)
    SCHEDULER_MODE  → "celery"  (24/7 on VM)
    ADMIN_AUTH_MODE → "jwt"     (secure over network)
"""
from pydantic_settings import BaseSettings
from pydantic import model_validator
from pathlib import Path
from typing import Literal
import secrets


class Settings(BaseSettings):

    # ──────────────────────────────────────────────────────────────────────
    # DEPLOYMENT MODE
    # ──────────────────────────────────────────────────────────────────────
    # CURRENT (laptop):  DEPLOYMENT_MODE = "local"
    # TO MIGRATE TO VM:  change to "cloud" — everything else auto-adjusts
    # ──────────────────────────────────────────────────────────────────────
    DEPLOYMENT_MODE: Literal["local", "cloud"] = "local"
    # [CLOUD VM] DEPLOYMENT_MODE: Literal["local", "cloud"] = "cloud"

    # ──────────────────────────────────────────────────────────────────────
    # DOMAIN & URLS
    # ──────────────────────────────────────────────────────────────────────
    DOMAIN:  str = "jobsmaticai.com"
    APP_URL: str = "https://app.jobsmaticai.com"
    API_URL: str = "https://api.jobsmaticai.com"  # Primary Render account (always set)

    # ── Render API URL Pool (multi-account scaling) ───────────────────────────
    # Add one line per Render account. Agent auto-detects how many are set.
    # Roles are distributed across accounts in parallel on each pipeline run.
    # Adding account 4: add RENDER_API_URL_4 in .env — zero code changes.
    #
    # Capacity: 1 account=200/mo | 2=400 | 3=600 | 4=800 | 5=1000 JSearch calls
    #
    # RENDER_API_URL_1 auto-falls-back to API_URL above if not explicitly set.
    # Only set these if you have separate Render accounts with separate JSearch keys.
    RENDER_API_URL_1: str = ""  # leave blank to use API_URL as primary
    RENDER_API_URL_2: str = ""  # https://api2.jobsmaticai.com  (account 2)
    RENDER_API_URL_3: str = ""  # https://api3.jobsmaticai.com  (account 3)
    RENDER_API_URL_4: str = ""  # https://api4.jobsmaticai.com  (account 4)
    RENDER_API_URL_5: str = ""  # https://api5.jobsmaticai.com  (account 5)

    # Agent network binding
    # local → 127.0.0.1  (localhost only, unreachable from network)
    # cloud → auto-set to 0.0.0.0 by model_validator below
    AGENT_HOST: str = "127.0.0.1"
    # [CLOUD VM] AGENT_HOST: str = "0.0.0.0"  # behind nginx reverse proxy
    AGENT_PORT: int = 7432

    # ──────────────────────────────────────────────────────────────────────
    # AI PROVIDER
    # ──────────────────────────────────────────────────────────────────────
    # CURRENT (free):  AI_PROVIDER = "ollama"  — runs on user's GPU/CPU
    # PAID UPGRADE:    AI_PROVIDER = "anthropic" or "openai"
    # CLOUD VM:        Keep "ollama" if VM has GPU, else switch to "anthropic"
    # ──────────────────────────────────────────────────────────────────────
    AI_PROVIDER: Literal["ollama", "anthropic", "openai"] = "ollama"
    # [CLOUD VM — no GPU] AI_PROVIDER: Literal["ollama", "anthropic", "openai"] = "anthropic"
    # [CLOUD VM — with GPU] AI_PROVIDER stays "ollama", set OLLAMA_HOST below

    OLLAMA_HOST:     str = "http://localhost:11434"
    # [CLOUD VM] OLLAMA_HOST: str = "http://ollama:11434"  # docker-compose service name
    OLLAMA_MODEL:    str = "llama3.1"
    OLLAMA_FALLBACK: str = "mistral"
    OLLAMA_TIMEOUT:  int = 180

    # ── Dual-LLM parallel processing (Tier addition) ──────────────────────────
    # DUAL_LLM_ENABLED=true → jobs split 50/50 between two models in parallel
    # DUAL_LLM_ENABLED=false → original single-LLM behaviour (default)
    # Zero new services. Zero cost. Both models run via same local Ollama.
    DUAL_LLM_ENABLED:        bool = False
    OLLAMA_MODEL_SECONDARY:  str  = "qwen2.5:7b"
    # [8GB RAM users] Set OLLAMA_MODEL_SECONDARY=qwen2.5:3b for lighter footprint

    # Uncomment when AI_PROVIDER = "anthropic"
    # ANTHROPIC_API_KEY      → Stored on cloud API server only (Render env vars)
    # [CLOUD VM / PAID] ANTHROPIC_API_KEY: str = "sk-ant-your-key-here"

    # Uncomment when AI_PROVIDER = "openai"
    # OPENAI_API_KEY         → Stored on cloud API server only (Render env vars)
    # [CLOUD VM / PAID] OPENAI_API_KEY: str = "sk-your-openai-key"

    CLOUD_AI_MODEL: str = "claude-sonnet-4-20250514"

    # ── SECRETS REMOVED FROM AGENT ────────────────────────────────────────────
    # The following are intentionally NOT in this file.
    # They live on api.jobsmaticai.com (Render env vars) ONLY.
    # Users who install this agent cannot access these values.
    #
    # ANTHROPIC_API_KEY    → set in Render: ANTHROPIC_API_KEY
    # OPENAI_API_KEY       → set in Render: OPENAI_API_KEY
    # RESEND_API_KEY       → set in Render: RESEND_API_KEY
    # SMTP_HOST/USER/PASS  → set in Render: SMTP_*
    # AWS_ACCESS_KEY       → set in Render: AWS_ACCESS_KEY_ID
    # AWS_SECRET_KEY       → set in Render: AWS_SECRET_ACCESS_KEY
    # SUPABASE_SVC_KEY     → set in Render: SUPABASE_SERVICE_ROLE_KEY
    # JSEARCH_API_KEY      → set in Render: JSEARCH_API_KEY
    # AI system prompts    → hardcoded in cloud/api/main.py (never downloaded)
    # ──────────────────────────────────────────────────────────────────────────

    # ──────────────────────────────────────────────────────────────────────
    # DATABASE BACKEND
    # ──────────────────────────────────────────────────────────────────────
    # CURRENT (free):   DB_BACKEND = "sqlite"  — encrypted file on disk
    # CLOUD VM UPGRADE: DB_BACKEND = "postgres" — shared across all users
    # ──────────────────────────────────────────────────────────────────────
    DB_BACKEND: Literal["sqlite", "postgres"] = "sqlite"
    # [CLOUD VM] DB_BACKEND: Literal["sqlite", "postgres"] = "postgres"

    DATA_DIR: Path = Path.home() / ".jobsmaticai"
    DB_PATH:  Path = Path.home() / ".jobsmaticai" / "jobsmatic.db"

    # Fill in when DB_BACKEND = "postgres"
    DATABASE_URL: str = ""
    # [CLOUD VM] DATABASE_URL: str = "postgresql+asyncpg://jobsmatic:password@db:5432/jobsmaticai"
    # [SUPABASE]  DATABASE_URL: str = "postgresql+asyncpg://postgres:password@db.xxx.supabase.co:5432/postgres"
    # [NEON]      DATABASE_URL: str = "postgresql+asyncpg://user:pass@ep-xxx.us-east-1.aws.neon.tech/jobsmaticai"

    # ──────────────────────────────────────────────────────────────────────
    # CACHE BACKEND  (JSearch API rate limit protection)
    # ──────────────────────────────────────────────────────────────────────
    # CURRENT (free):   CACHE_BACKEND = "memory"  — resets on restart
    # CLOUD VM UPGRADE: CACHE_BACKEND = "redis"   — persistent, shared
    # ──────────────────────────────────────────────────────────────────────
    CACHE_BACKEND: Literal["memory", "redis"] = "memory"
    # [CLOUD VM] CACHE_BACKEND: Literal["memory", "redis"] = "redis"

    JSEARCH_CACHE_TTL_HOURS: int = 24

    # Fill in when CACHE_BACKEND = "redis"
    REDIS_URL: str = ""
    # [CLOUD VM — self-hosted] REDIS_URL: str = "redis://:password@redis:6379/0"
    # [CLOUD VM — Upstash]     REDIS_URL: str = "rediss://default:token@endpoint.upstash.io:6379"

    # ──────────────────────────────────────────────────────────────────────
    # EMAIL PROVIDER
    # ──────────────────────────────────────────────────────────────────────
    # CURRENT (free):      EMAIL_PROVIDER = "log"     — writes to agent log
    # FREE UPGRADE:        EMAIL_PROVIDER = "resend"  — 3,000 emails/month free
    # CLOUD VM / PAID:     EMAIL_PROVIDER = "smtp"    — full SMTP control
    # ──────────────────────────────────────────────────────────────────────
    EMAIL_PROVIDER: Literal["log", "resend", "smtp"] = "log"
    # [FREE UPGRADE]  EMAIL_PROVIDER: Literal["log", "resend", "smtp"] = "resend"
    # [CLOUD VM]      EMAIL_PROVIDER: Literal["log", "resend", "smtp"] = "resend"

    # RESEND_API_KEY         → Stored on cloud API server only (Render env vars)
    # [FREE/CLOUD]  RESEND_API_KEY: str = "re_your-resend-key-here"

    # SMTP_HOST              → Stored on cloud API server only (Render env vars)
    SMTP_PORT: int = 587
    # SMTP_USER              → Stored on cloud API server only (Render env vars)
    # SMTP_PASS              → Stored on cloud API server only (Render env vars)
    # [CLOUD VM — SMTP] SMTP_HOST: str = "smtp.gmail.com"
    # [CLOUD VM — SMTP] SMTP_PORT: int = 587
    # [CLOUD VM — SMTP] SMTP_USER: str = "you@jobsmaticai.com"
    # [CLOUD VM — SMTP] SMTP_PASS: str = "your-app-password"

    FROM_EMAIL: str = "noreply@jobsmaticai.com"
    NOTIFY_EMAIL:   bool = False
    # [CLOUD VM] NOTIFY_EMAIL: bool = True

    # ──────────────────────────────────────────────────────────────────────
    # STORAGE BACKEND  (resume PDF files)
    # ──────────────────────────────────────────────────────────────────────
    # CURRENT:    STORAGE_BACKEND = "local"  — files on user's disk
    # CLOUD VM:   STORAGE_BACKEND = "s3"     — AWS S3 or compatible
    # ──────────────────────────────────────────────────────────────────────
    STORAGE_BACKEND: Literal["local", "s3", "supabase"] = "local"
    # [CLOUD VM] STORAGE_BACKEND: Literal["local", "s3", "supabase"] = "s3"

    PROFILES_DIR: Path = Path.home() / ".jobsmaticai" / "profiles"

    S3_BUCKET: str = ""
    S3_REGION: str = "us-east-1"
    # [CLOUD VM] S3_BUCKET: str = "jobsmaticai-profiles"
    # [CLOUD VM] S3_REGION: str = "us-east-1"

    # AWS_ACCESS_KEY         → Stored on cloud API server only (Render env vars)
    # AWS_SECRET_KEY         → Stored on cloud API server only (Render env vars)
    # AWS_ACCESS_KEY         → Stored on cloud API server only (Render env vars)
    # AWS_SECRET_KEY         → Stored on cloud API server only (Render env vars)

    # SUPABASE_URL           → Stored on cloud API server only (Render env vars)
    # SUPABASE_ANON_KEY      → Stored on cloud API server only (Render env vars)
    # SUPABASE_SVC_KEY       → Stored on cloud API server only (Render env vars)
    # [CLOUD VM — Supabase storage] SUPABASE_URL: str = "https://xxx.supabase.co"
    # [CLOUD VM — Supabase storage] SUPABASE_SVC_KEY: str = "service-role-key"

    # ──────────────────────────────────────────────────────────────────────
    # ENCRYPTION KEY STORAGE
    # ──────────────────────────────────────────────────────────────────────
    # CURRENT:   KEYCHAIN_BACKEND = "file"        — chmod 600 file
    # UPGRADE:   KEYCHAIN_BACKEND = "os_keychain" — macOS/Linux/Windows vault
    # ──────────────────────────────────────────────────────────────────────
    KEYCHAIN_BACKEND: Literal["file", "os_keychain"] = "file"
    # [SECURITY UPGRADE] KEYCHAIN_BACKEND: Literal["file", "os_keychain"] = "os_keychain"

    # ──────────────────────────────────────────────────────────────────────
    # SCHEDULER MODE
    # ──────────────────────────────────────────────────────────────────────
    # CURRENT:    SCHEDULER_MODE = "local"  — APScheduler in-process
    # CLOUD VM:   auto-set to "celery" when DEPLOYMENT_MODE = "cloud"
    #             (override here only if you want celery on laptop too)
    # ──────────────────────────────────────────────────────────────────────
    SCHEDULER_MODE: Literal["local", "celery"] = "local"
    # [CLOUD VM — manual override] SCHEDULER_MODE: Literal["local", "celery"] = "celery"

    CELERY_BROKER: str = ""
    # [CLOUD VM] CELERY_BROKER: str = "redis://:password@redis:6379/0"

    DAILY_RUN_HOUR:          int   = 7
    CATCHUP_THRESHOLD_HOURS: int   = 20

    # ──────────────────────────────────────────────────────────────────────
    # RATE LIMITING
    # ──────────────────────────────────────────────────────────────────────
    # CURRENT:   RATE_LIMIT_BACKEND = "memory"  — per-process counter
    # CLOUD VM:  RATE_LIMIT_BACKEND = "redis"   — shared across workers
    # ──────────────────────────────────────────────────────────────────────
    RATE_LIMIT_BACKEND: Literal["memory", "redis"] = "memory"
    # [CLOUD VM] RATE_LIMIT_BACKEND: Literal["memory", "redis"] = "redis"

    RATE_LIMIT_PER_MINUTE:    int = 100
    MAX_APPLICATIONS_PER_DAY: int = 50

    # ──────────────────────────────────────────────────────────────────────
    # SECURITY
    # ──────────────────────────────────────────────────────────────────────
    # CURRENT:    mTLS on, admin via header secret
    # CLOUD VM:   mTLS auto-off (nginx handles TLS), admin via JWT
    # ──────────────────────────────────────────────────────────────────────
    MTLS_ENABLED: bool = True
    # [CLOUD VM] MTLS_ENABLED: bool = False  # auto-set by model_validator

    SECRET_KEY: str = secrets.token_hex(32)

    ADMIN_AUTH_MODE: Literal["header", "jwt"] = "header"
    # [CLOUD VM] ADMIN_AUTH_MODE: Literal["header", "jwt"] = "jwt"  # auto-set

    ADMIN_SECRET: str = ""
    # Set this to a strong random string in your .env — never commit it

    JWT_SECRET: str = ""
    # [CLOUD VM] JWT_SECRET: str = "generate-with: python3 -c \"import secrets; print(secrets.token_hex(32))\""

    # ──────────────────────────────────────────────────────────────────────
    # AUTOMATION  (explicit opt-in required)
    # ──────────────────────────────────────────────────────────────────────
    AUTO_APPLY_ENABLED:    bool = False  # set True to enable
    LINKEDIN_APPLY:        bool = False  # set True only after reading LinkedIn ToS
    APPLY_RETRY_LIMIT:     int  = 3
    APPLY_ROLLBACK_ON_FAIL: bool = True

    # ──────────────────────────────────────────────────────────────────────
    # NOTIFICATIONS
    # ──────────────────────────────────────────────────────────────────────
    NOTIFY_DESKTOP: bool = True
    # [CLOUD VM] NOTIFY_DESKTOP: bool = False  # no desktop on a server

    # ──────────────────────────────────────────────────────────────────────
    # MATCHING
    # ──────────────────────────────────────────────────────────────────────
    MIN_MATCH_SCORE: float = 60.0

    # ──────────────────────────────────────────────────────────────────────
    # PLATFORM
    # ──────────────────────────────────────────────────────────────────────
    CERT_DIR:      Path = Path.home() / ".jobsmaticai" / "certs"
    LOG_DIR:       Path = Path.home() / ".jobsmaticai" / "logs"
    # [CLOUD VM] LOG_DIR: Path = Path("/var/log/jobsmaticai")

    DEV_MODE:      bool = False
    LOG_LEVEL:     str  = "info"
    AGENT_VERSION: str  = "1.0.0"


    # ── Feature flags (Tier 1-3 additions) ────────────────────────────────
    # All default to sensible values — $0 cost regardless of setting
    HUMAN_SIM_ENABLED:   bool = True    # Tier 1: random typing delays in Playwright
    APPLY_MODE:          str  = "copilot"  # Tier 1: copilot|autopilot
    JOB_SUMMARY_ENABLED: bool = True    # Tier 3: generate 3-bullet job summary
    REMOTE_ONLY:         bool = False   # Tier 2: filter remote jobs only
    VISA_SPONSORSHIP:    bool = False   # Tier 2: filter visa sponsorship jobs

    class Config:
        env_file = str(Path.home() / ".jobsmaticai" / ".env")
        # [CLOUD VM] env_file = "/etc/jobsmaticai/.env"
        env_file_encoding = "utf-8"
        extra = "ignore"

    # ── Auto-derive cloud settings ─────────────────────────────────────────
    @model_validator(mode="after")
    def apply_deployment_mode(self) -> "Settings":
        if self.DEPLOYMENT_MODE == "cloud":
            if self.AGENT_HOST == "127.0.0.1":
                object.__setattr__(self, "AGENT_HOST", "0.0.0.0")
            object.__setattr__(self, "MTLS_ENABLED", False)
            if self.SCHEDULER_MODE == "local":
                object.__setattr__(self, "SCHEDULER_MODE", "celery")
            if self.ADMIN_AUTH_MODE == "header":
                object.__setattr__(self, "ADMIN_AUTH_MODE", "jwt")
            # Desktop notifications don't work on a server
            object.__setattr__(self, "NOTIFY_DESKTOP", False)
        return self

    def ensure_dirs(self):
        if self.DEPLOYMENT_MODE == "local":
            for d in [self.DATA_DIR, self.CERT_DIR, self.LOG_DIR, self.PROFILES_DIR]:
                d.mkdir(parents=True, exist_ok=True)
        else:
            # Cloud VM: only create log dir (data goes to DB/S3)
            self.LOG_DIR.mkdir(parents=True, exist_ok=True)

    # ── Convenience helpers ────────────────────────────────────────────────
    def is_local(self)         -> bool: return self.DEPLOYMENT_MODE == "local"
    def is_cloud(self)         -> bool: return self.DEPLOYMENT_MODE == "cloud"
    def using_local_ai(self)   -> bool: return self.AI_PROVIDER == "ollama"
    def using_cloud_ai(self)   -> bool: return self.AI_PROVIDER in ("anthropic", "openai")
    def using_local_db(self)   -> bool: return self.DB_BACKEND == "sqlite"
    def using_cloud_db(self)   -> bool: return self.DB_BACKEND == "postgres"
    def email_enabled(self)    -> bool: return self.EMAIL_PROVIDER != "log"
    def cache_persistent(self) -> bool: return self.CACHE_BACKEND == "redis"
    def apply_allowed(self)    -> bool: return self.AUTO_APPLY_ENABLED


settings = Settings()
settings.ensure_dirs()
