"""
Database layer — backend-agnostic.
SCHEMA UPDATED: cover_letter, ats_score, ats_keywords, outcome, outcome_date,
                salary fields in job_listings, job_summary, chat_messages table.
"""
import json
import uuid
import secrets
import logging
from pathlib import Path
from app.config import settings

log = logging.getLogger("jobsmaticai.db")


def _get_or_create_db_key() -> str:
    if settings.DB_BACKEND != "sqlite":
        return ""
    from app.security.keychain import store_key, load_key
    key = load_key("db_encryption_key")
    if key:
        return key
    key = secrets.token_hex(32)
    if not store_key("db_encryption_key", key):
        p = settings.DATA_DIR / ".db_key"
        p.write_text(key); p.chmod(0o600)
    return key


DB_KEY = _get_or_create_db_key()

SCHEMA = """
CREATE TABLE IF NOT EXISTS profiles (
    id          TEXT PRIMARY KEY,
    user_id     TEXT DEFAULT 'local',
    role_name   TEXT NOT NULL,
    role_tags   TEXT DEFAULT '[]',
    file_path   TEXT,
    parsed_text TEXT,
    is_active   INTEGER DEFAULT 1,
    created_at  TEXT DEFAULT (datetime('now')),
    updated_at  TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS job_listings (
    id            TEXT PRIMARY KEY,
    external_id   TEXT UNIQUE,
    title         TEXT NOT NULL,
    company       TEXT NOT NULL,
    location      TEXT,
    platform      TEXT,
    url           TEXT,
    description   TEXT,
    posted_at     TEXT,
    scraped_at    TEXT DEFAULT (datetime('now')),
    salary_min    REAL,
    salary_max    REAL,
    salary_currency TEXT,
    remote_type   TEXT,
    job_summary   TEXT
);

CREATE TABLE IF NOT EXISTS applications (
    id              TEXT PRIMARY KEY,
    user_id         TEXT DEFAULT 'local',
    job_listing_id  TEXT REFERENCES job_listings(id),
    profiles_used   TEXT DEFAULT '[]',
    blend_type      TEXT DEFAULT 'single',
    match_score     REAL,
    ats_score       REAL,
    ats_keywords    TEXT DEFAULT '{}',
    tailored_resume TEXT,
    cover_letter    TEXT,
    tailored_pdf    TEXT,
    req_gaps        TEXT DEFAULT '[]',
    bullet_changes  TEXT DEFAULT '[]',
    interview_qs    TEXT DEFAULT '[]',
    kb_datapoints   TEXT DEFAULT '[]',
    status          TEXT DEFAULT 'pending',
    outcome         TEXT,
    outcome_date    TEXT,
    apply_error     TEXT,
    applied_at      TEXT,
    created_at      TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS agent_state (
    key        TEXT PRIMARY KEY,
    value      TEXT,
    updated_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS user_settings (
    id                INTEGER PRIMARY KEY DEFAULT 1,
    daily_limit       INTEGER DEFAULT 50,
    auto_apply        INTEGER DEFAULT 0,
    apply_mode        TEXT DEFAULT 'copilot',
    notify_desktop    INTEGER DEFAULT 1,
    notify_email      INTEGER DEFAULT 0,
    stealth_mode      INTEGER DEFAULT 1,
    user_email        TEXT DEFAULT '',
    min_match_score   REAL DEFAULT 60.0,
    daily_run_hour    INTEGER DEFAULT 7,
    ollama_model      TEXT DEFAULT 'llama3.1',
    remote_only       INTEGER DEFAULT 0,
    visa_sponsorship  INTEGER DEFAULT 0,
    updated_at        TEXT DEFAULT (datetime('now'))
);
INSERT OR IGNORE INTO user_settings (id) VALUES (1);

CREATE TABLE IF NOT EXISTS chat_messages (
    id          TEXT PRIMARY KEY,
    role        TEXT NOT NULL,
    content     TEXT NOT NULL,
    created_at  TEXT DEFAULT (datetime('now'))
);
"""

# Schema migration for existing DBs (adds columns safely if missing)
MIGRATIONS = [
    "ALTER TABLE applications ADD COLUMN cover_letter TEXT",
    "ALTER TABLE applications ADD COLUMN ats_score REAL",
    "ALTER TABLE applications ADD COLUMN ats_keywords TEXT DEFAULT '{}'",
    "ALTER TABLE applications ADD COLUMN outcome TEXT",
    "ALTER TABLE applications ADD COLUMN outcome_date TEXT",
    "ALTER TABLE job_listings ADD COLUMN salary_min REAL",
    "ALTER TABLE job_listings ADD COLUMN salary_max REAL",
    "ALTER TABLE job_listings ADD COLUMN salary_currency TEXT",
    "ALTER TABLE job_listings ADD COLUMN remote_type TEXT",
    "ALTER TABLE job_listings ADD COLUMN job_summary TEXT",
    "ALTER TABLE user_settings ADD COLUMN apply_mode TEXT DEFAULT 'copilot'",
    "ALTER TABLE user_settings ADD COLUMN stealth_mode INTEGER DEFAULT 1",
    "ALTER TABLE user_settings ADD COLUMN remote_only INTEGER DEFAULT 0",
    "ALTER TABLE user_settings ADD COLUMN visa_sponsorship INTEGER DEFAULT 0",
]


async def _sqlite_conn():
    import aiosqlite
    db = await aiosqlite.connect(str(settings.DB_PATH))
    if DB_KEY:
        await db.execute(f"PRAGMA key = '{DB_KEY}'")
    await db.execute("PRAGMA journal_mode=WAL")
    await db.execute("PRAGMA foreign_keys=ON")
    db.row_factory = aiosqlite.Row
    return db


_pg_pool = None

async def _get_pg_pool():
    global _pg_pool
    if _pg_pool is None:
        from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
        from sqlalchemy.orm import sessionmaker
        engine = create_async_engine(settings.DATABASE_URL, pool_size=5, max_overflow=10)
        _pg_pool = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    return _pg_pool


async def get_db():
    if settings.DB_BACKEND == "postgres":
        pool = await _get_pg_pool()
        return pool()
    return await _sqlite_conn()


async def init_db():
    if settings.DB_BACKEND == "sqlite":
        async with await get_db() as db:
            await db.executescript(SCHEMA)
            # Run safe migrations for existing databases
            for migration in MIGRATIONS:
                try:
                    await db.execute(migration)
                except Exception:
                    pass  # Column already exists — safe to ignore
            await db.commit()
        log.info(f"SQLite database ready at {settings.DB_PATH}")
    else:
        log.info("Postgres mode — skipping SQLite schema init. Run Alembic migrations.")


async def get_state(key: str) -> str | None:
    async with await get_db() as db:
        async with db.execute("SELECT value FROM agent_state WHERE key=?", (key,)) as cur:
            row = await cur.fetchone()
            return row["value"] if row else None


async def set_state(key: str, value: str):
    async with await get_db() as db:
        await db.execute(
            "INSERT INTO agent_state(key,value,updated_at) VALUES(?,?,datetime('now')) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at",
            (key, value),
        )
        await db.commit()
