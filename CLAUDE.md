# JobsmaticAI — Complete Project Documentation
**Domain:** jobsmaticai.com | **Version:** 3.0 (Local-First) | **Stack:** Python + FastAPI + Ollama + SQLite

---

## Table of Contents
1. [What This App Does](#1-what-this-app-does)
2. [Architecture — V3 Local-First](#2-architecture--v3-local-first)
3. [What Changed from V2](#3-what-changed-from-v2)
4. [Full 8-Stage Pipeline](#4-full-8-stage-pipeline)
5. [User Roles & Permissions](#5-user-roles--permissions)
6. [Security Model — 7 Layers](#6-security-model--7-layers)
7. [Database Schema (SQLite)](#7-database-schema-sqlite)
8. [Local AI Models (Ollama)](#8-local-ai-models-ollama)
9. [Scheduler & Offline Recovery](#9-scheduler--offline-recovery)
10. [Project Folder Structure](#10-project-folder-structure)
11. [API Reference](#11-api-reference)
12. [Build Roadmap](#12-build-roadmap)
13. [Cost Breakdown](#13-cost-breakdown)
14. [Coding Rules](#14-coding-rules)
15. [Environment Variables](#15-environment-variables)

---

## 1. What This App Does

**JobsmaticAI** (jobsmaticai.com) is a role-agnostic, local-first job automation platform that:

- Lets any user upload multiple resume profiles for different roles they're targeting
- Automatically searches job listings daily from LinkedIn, Indeed, Dice and more
- Uses a **local AI model (Ollama/Llama)** to match, tailor, and blend profiles per job
- Catalogs every requirement gap and resume bullet change per application
- Generates FAANG-tier interview prep: top 5 questions + 8 knowledge base datapoints
- Auto-submits Easy Apply / Quick Apply via Playwright browser automation
- Tracks every application with full records in an **encrypted local SQLite database**
- Runs entirely on the user's laptop — **zero personal data ever stored in the cloud**
- Supports 50+ users simultaneously — each user's data stays on their own machine

---

## 2. Architecture — V3 Local-First

```
┌─────────────────────────────────────────────────────────────┐
│                  USER'S BROWSER                              │
│         https://app.jobsmaticai.com (Vercel)                 │
└─────────────────┬───────────────────────────────────────────┘
                  │ mTLS (client cert)
                  │ HTTPS to localhost only
┌─────────────────▼───────────────────────────────────────────┐
│           LOCAL AGENT (user's laptop)                        │
│           https://127.0.0.1:7432                             │
│                                                              │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────────┐   │
│  │  FastAPI     │  │ APScheduler  │  │  Playwright      │   │
│  │  (agent API) │  │ (daily runs) │  │  (auto-apply)    │   │
│  └──────┬───────┘  └──────┬───────┘  └──────────────────┘   │
│         │                 │                                   │
│  ┌──────▼─────────────────▼────────────────────────────┐     │
│  │  SQLite + SQLCipher (AES-256 encrypted)              │     │
│  │  ~/.jobsmaticai/jobsmatic.db                         │     │
│  └─────────────────────────────────────────────────────┘     │
│                                                              │
│  ┌─────────────────────────────────────────────────────┐     │
│  │  Ollama — Local LLM (Llama 3.1 8B / Mistral 7B)     │     │
│  │  http://localhost:11434 (never touches internet)     │     │
│  └─────────────────────────────────────────────────────┘     │
└──────────────────────────────────────────────────────────────┘
                  │
                  │ HTTPS (API key proxied)
┌─────────────────▼───────────────────────────────────────────┐
│  CLOUD (minimal — stateless)                                 │
│  api.jobsmaticai.com → Render free tier                      │
│  (Only proxies JSearch API key — stores NOTHING)             │
└──────────────────────────────────────────────────────────────┘
```

**Key principle:** The cloud only knows you exist (auth). Everything else stays on your laptop.

---

## 3. What Changed from V2

| Component | V2 (Cloud) | V3 (Local-First) |
|-----------|-----------|-----------------|
| AI engine | Claude API (Anthropic, cloud) | Ollama local LLM (Llama 3.1 8B) |
| Database | PostgreSQL on Supabase | SQLite + SQLCipher on laptop |
| File storage | Supabase Storage bucket | User's local disk only |
| Scheduler | Celery Beat + Redis (cloud) | APScheduler on laptop |
| Automation | Playwright on Render server | Playwright on user's laptop |
| Backend | Full FastAPI on Render | Thin proxy on Render (stateless) |
| Auth | Supabase Auth (cloud) | Supabase Auth — identity only |
| Security | PostgreSQL RLS | mTLS + localhost binding |
| Domain | None (Vercel auto URL) | jobsmaticai.com |
| Monthly cost | ~$25–40 | **$0** |

**What stayed exactly the same:** All 8 pipeline stages, multi-role blending, requirements catalog, interview prep, analytics dashboard, Docker + CI/CD.

---

## 4. Full 8-Stage Pipeline

```
Stage 0: Profile Vault      → User uploads PDFs → parsed to text → stored in SQLite
Stage 1: Role Router        → AI scores job vs all profiles → single or blend decision
Stage 2: Job Scraper        → Fetch listings via api.jobsmaticai.com proxy (JSearch)
Stage 3: AI Tailor          → Ollama LLM rewrites bullets, scores match, logs changes
Stage 4: Requirements Catalog → Gap detection + bullet change log saved per application
Stage 5: Interview Prep     → 5 FAANG-style Qs + 8 KB datapoints generated locally
Stage 6: Apply              → Playwright submits Easy Apply / queues manual review
Stage 7: Tracker            → Full record saved to SQLite: resume, catalog, prep, date
```

**Catch-up logic (Stage 2 on startup):**
- On every agent startup, reads `last_run_at` from SQLite
- If gap > 20 hours → trigger catch-up run immediately
- Duplicate-apply guard: checks `external_id` before every application
- Notifies user via dashboard banner after catch-up completes

---

## 5. User Roles & Permissions

### Role: `user` (everyone who installs the agent)
- Full control over their own data on their own machine
- Upload/delete profiles, view applications, configure settings
- No other user can ever access their data (data is physically on their laptop)
- Max 50 applications/day (configurable)

### Role: `admin` (you — platform owner)
- Access to cloud API logs and error traces (no user data — cloud stores none)
- Can push agent updates via GitHub → CI/CD pipeline
- Can see aggregate usage stats (number of installs — not personal data)
- **Cannot** access any user's SQLite database or resume files (they're on user machines)

### Role: `worker` (the local agent process itself)
- Reads user's local profiles and settings
- Writes application records to local SQLite
- Calls Ollama API on localhost
- Calls cloud proxy for job listings only
- No external data transmission of personal content

---

## 6. Security Model — 7 Layers

### Layer 1 — Authentication (Supabase Auth)
- Email + Google OAuth login via Supabase free tier
- JWT tokens expire automatically, verified on app load
- Passwords hashed by Supabase (bcrypt) — not readable by anyone
- MFA available to all users

### Layer 2 — mTLS (mutual TLS between browser and agent)
- Agent generates a unique CA + server + client certificate on first install
- Browser must present the client cert to talk to the agent
- Cert is tied to jobsmaticai.com organization — forged certs rejected
- Only pages served from app.jobsmaticai.com can present the cert

### Layer 3 — Localhost binding
- Agent binds to `127.0.0.1:7432` only — not `0.0.0.0`
- Unreachable from the internet, local network, or other machines
- Even on a shared WiFi network, no other device can reach the agent

### Layer 4 — Database encryption (SQLCipher AES-256)
- SQLite database encrypted at rest with a unique per-user key
- Key generated on first run, stored at `~/.jobsmaticai/.db_key` (chmod 600)
- Even if the laptop is stolen, DB is unreadable without the key file

### Layer 5 — Local AI (no data to cloud AI)
- All resume text processed by Ollama locally
- No data sent to Anthropic, OpenAI, or any cloud AI service
- Ollama binds to localhost only — not exposed to network

### Layer 6 — Secrets management
- No API keys on the user's machine (JSearch key lives on cloud proxy only)
- All config in `~/.jobsmaticai/.env` (not in the repo)
- `.gitignore` covers all key files, DB files, and certs

### Layer 7 — HTTPS / Transport encryption
- Agent serves HTTPS with a self-signed cert (TLS 1.3)
- Cloud proxy on Render enforces HTTPS — HTTP rejected
- Frontend on Vercel enforces HTTPS — HTTP redirected
- All traffic browser ↔ agent ↔ cloud is encrypted end to end

---

## 7. Database Schema (SQLite)

```sql
-- All tables in ~/.jobsmaticai/jobsmatic.db (AES-256 encrypted)

profiles (id, role_name, role_tags, file_path, parsed_text, is_active, created_at)
job_listings (id, external_id, title, company, location, platform, url, description, posted_at)
applications (id, job_listing_id, profiles_used, blend_type, match_score,
              tailored_resume, req_gaps, bullet_changes, interview_qs,
              kb_datapoints, status, applied_at, created_at)
agent_state (key, value, updated_at)      -- last_run_at, etc.
user_settings (daily_limit, auto_apply, min_match_score, daily_run_hour, ollama_model)
```

---

## 8. Local AI Models (Ollama)

| Model | RAM needed | Quality | Best for |
|-------|-----------|---------|----------|
| **Llama 3.1 8B** ★ | ~5 GB | ★★★★☆ | Default — best balance |
| Mistral 7B | ~5 GB | ★★★★☆ | Fallback — great JSON output |
| Phi-3 Mini 3.8B | ~2.5 GB | ★★★☆☆ | Low RAM laptops |
| Gemma 2 9B | ~6 GB | ★★★★★ | Best quality, needs 8GB+ RAM |

Users can switch models in the dashboard settings at any time.

---

## 9. Scheduler & Offline Recovery

```python
# On every agent startup:
def check_missed_runs():
    last = db.get("last_run_at")
    gap  = now() - last
    if gap > 20 hours:
        run_pipeline(catch_up=True)   # Fire immediately
    # else: today already ran — wait for next scheduled time

# Daily schedule: 7:00 AM UTC (configurable)
# Duplicate guard: checks external_id before every application
# Max per day: 50 (configurable per user)
```

---

## 10. Project Folder Structure

```
jobsmaticai/
├── agent/                          # Runs on user's laptop
│   ├── app/
│   │   ├── main.py                 # FastAPI entry point (localhost:7432)
│   │   ├── config.py               # Settings from ~/.jobsmaticai/.env
│   │   ├── ai/
│   │   │   └── pipeline.py         # Ollama: tailor, blend, interview prep
│   │   ├── api/
│   │   │   ├── profiles.py         # Upload + parse PDFs
│   │   │   ├── dashboard.py        # Analytics endpoints
│   │   │   └── endpoints.py        # Jobs, apply, settings
│   │   ├── db/
│   │   │   └── database.py         # SQLite + SQLCipher setup
│   │   ├── jobs/
│   │   │   └── scraper.py          # Fetch via cloud proxy
│   │   ├── scheduler/
│   │   │   └── runner.py           # APScheduler + catch-up logic
│   │   └── security/
│   │       └── mtls.py             # mTLS cert generation + verification
│   ├── Dockerfile
│   └── requirements.txt
├── cloud/
│   ├── api/                        # Thin proxy on Render (stateless)
│   │   ├── main.py
│   │   └── requirements.txt
│   └── frontend/                   # Next.js on Vercel
│       └── app/
│           ├── dashboard/          # Analytics dashboard
│           ├── profiles/           # Profile management
│           ├── applications/       # Application tracker
│           └── interview-prep/     # Interview prep viewer
├── scripts/
│   └── install.sh                  # One-command installer
├── .github/
│   └── workflows/
│       └── ci.yml                  # Test → build → deploy
├── docker-compose.yml              # Local dev stack
├── CLAUDE.md                       # This file
└── README.md
```

---

## 11. API Reference

### Local Agent (https://localhost:7432)

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/health` | Agent health (no auth) |
| GET | `/profiles/` | List all profiles |
| POST | `/profiles/` | Upload PDF + parse |
| PUT | `/profiles/{id}` | Update profile metadata |
| DELETE | `/profiles/{id}` | Delete profile + file |
| GET | `/dashboard/stats` | Overall stats |
| GET | `/dashboard/by-day` | Applications per day |
| GET | `/dashboard/gaps` | Top skill gaps |
| GET | `/dashboard/recent` | Recent applications |
| GET | `/dashboard/application/{id}` | Full application record |
| GET | `/jobs/` | List scraped jobs |
| POST | `/jobs/run-now` | Trigger pipeline manually |
| GET | `/apply/` | List applications |
| POST | `/apply/{id}/submit` | Mark as submitted |
| GET | `/settings/` | Get user settings |
| PUT | `/settings/` | Update settings |
| GET | `/settings/status` | Agent + Ollama status |

### Cloud Proxy (https://api.jobsmaticai.com)

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/health` | Proxy health |
| GET | `/jobs/search` | Fetch jobs (proxies JSearch key) |

---

## 12. Build Roadmap

### Phase 1 — Foundation (Week 1–2)
- [ ] Create GitHub repo: github.com/venkatanagads/jobsmaticai
- [ ] Deploy cloud API proxy to Render (api.jobsmaticai.com)
- [ ] Deploy frontend to Vercel (app.jobsmaticai.com)
- [ ] Configure DNS: jobsmaticai.com → Vercel, api.jobsmaticai.com → Render
- [ ] Set up Supabase free tier for auth only
- [ ] Test installer script on macOS and Linux

### Phase 2 — Agent core (Week 3–4)
- [ ] SQLite schema + encryption working
- [ ] PDF upload + PyMuPDF parsing
- [ ] Ollama integration + JSON prompt testing
- [ ] JSearch proxy returning real job listings
- [ ] Scheduler + catch-up logic tested

### Phase 3 — Full pipeline (Week 5–6)
- [ ] AI tailor + blend working end to end
- [ ] Requirements catalog + bullet change log
- [ ] Interview prep generation
- [ ] Playwright Easy Apply automation

### Phase 4 — Dashboard + launch (Week 7–8)
- [ ] Analytics dashboard connected to agent API
- [ ] mTLS cert install flow polished
- [ ] Installer script tested on fresh machines
- [ ] Public launch at jobsmaticai.com

---

## 13. Cost Breakdown

| Service | Plan | Cost | Purpose |
|---------|------|------|---------|
| Supabase | Free | $0 | Auth only (no data stored) |
| Render | Free | $0 | Cloud API proxy (stateless) |
| Vercel | Free | $0 | Frontend (app.jobsmaticai.com) |
| Ollama | Free | $0 | Local LLM (runs on user's laptop) |
| SQLite | Free | $0 | Local encrypted database |
| GitHub | Free | $0 | Source control + CI/CD |
| JSearch | Free tier | $0 | 200 job searches/month |
| **Total** | | **$0/mo** | Forever on free tiers |

Only cost that scales: JSearch paid tier ($10/mo) if you exceed 200 searches/month.

---

## 14. Coding Rules

- Python 3.11+ required
- All async — FastAPI is async-first, use `async/await` everywhere
- Type hints on every function
- No raw SQL strings — use parameterized queries in aiosqlite
- Never log resume content or personal data
- Never send personal data to any cloud service (only job listings fetched from cloud)
- All secrets in `~/.jobsmaticai/.env` — never in source code
- Tests in pytest — one test per API endpoint minimum

---

## 15. Environment Variables

### Agent (`~/.jobsmaticai/.env`)
```bash
DOMAIN=jobsmaticai.com
APP_URL=https://app.jobsmaticai.com
AGENT_PORT=7432
OLLAMA_MODEL=llama3.1
OLLAMA_FALLBACK=mistral
DAILY_RUN_HOUR=7
MAX_APPLICATIONS_PER_DAY=50
MIN_MATCH_SCORE=60.0
DEV_MODE=false
```

### Cloud API (`cloud/api/.env`)
```bash
JSEARCH_API_KEY=your-rapidapi-key-here
```

### Frontend (`cloud/frontend/.env.local`)
```bash
NEXT_PUBLIC_AGENT_URL=https://localhost:7432
NEXT_PUBLIC_API_URL=https://api.jobsmaticai.com
NEXT_PUBLIC_SUPABASE_URL=https://your-project.supabase.co
NEXT_PUBLIC_SUPABASE_ANON_KEY=your-anon-key
```

---

*Last updated: May 18, 2026 — V3 local-first architecture, domain: jobsmaticai.com*
*Owner: jobsmaticai.com | Stack: Python + FastAPI + Ollama + SQLite + mTLS*
