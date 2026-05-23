# JobsmaticAI 🚀
**jobsmaticai.com** — AI-powered local-first job automation platform

> Apply to hundreds of jobs daily, automatically — using AI that runs entirely on your laptop. Zero cloud storage. Zero per-month cost.

---

## How it works

1. **Install** the local agent on your laptop (one command)
2. **Upload** your resume PDFs — one per role you're targeting
3. **Open** app.jobsmaticai.com — the agent runs in the background
4. **Every morning** the agent scrapes jobs, tailors your resume using a local AI model, generates interview prep, and submits applications automatically
5. **Check** your dashboard for stats, catalogs, and interview prep — all stored locally

---

## Key features

- 🤖 **Local AI** — Llama 3.1 8B via Ollama. Your resume never leaves your laptop
- 🗄️ **Local database** — SQLite encrypted with AES-256. Zero cloud storage
- 👔 **Multi-role** — upload profiles for Data Engineer, Program Manager, etc. AI blends them for overlap jobs
- 📋 **Requirements catalog** — every gap and bullet change logged per application
- 🎯 **Interview prep** — top 5 FAANG-style questions + 8 KB datapoints per job
- 📊 **Analytics dashboard** — applications by day, platform, role, and skill gaps
- 🔒 **mTLS security** — only app.jobsmaticai.com can talk to your local agent
- 🔄 **Catch-up logic** — if your laptop was off, runs automatically on next startup

---

## Quick install

```bash
# macOS or Linux — one command
curl -sSL https://app.jobsmaticai.com/install.sh | bash
```

This installs Ollama, downloads Llama 3.1 8B, sets up the agent, generates security certs, and registers it as a startup service.

---

## Stack

| Layer | Technology |
|-------|-----------|
| Local agent | Python 3.11 + FastAPI |
| Local AI | Ollama (Llama 3.1 8B / Mistral 7B) |
| Local database | SQLite + SQLCipher (AES-256) |
| Browser automation | Playwright (Python) |
| Scheduler | APScheduler + catch-up logic |
| Security | mTLS + localhost binding + HTTPS |
| Cloud (minimal) | Render (API proxy) + Vercel (frontend) |
| Auth | Supabase free tier (identity only) |
| CI/CD | GitHub Actions → Docker → Render + Vercel |

---

## Monthly cost: $0

| Service | Cost |
|---------|------|
| Supabase (auth only) | Free |
| Render (thin proxy) | Free |
| Vercel (frontend) | Free |
| Ollama (local LLM) | Free |
| SQLite (local DB) | Free |
| **Total** | **$0/mo** |

---

## Project structure

```
jobsmaticai/
├── agent/          # Local Python agent (runs on laptop)
├── cloud/
│   ├── api/        # Thin Render proxy (stateless)
│   └── frontend/   # Next.js on Vercel
├── scripts/
│   └── install.sh  # One-command installer
├── CLAUDE.md       # Full technical documentation
└── README.md
```

See [CLAUDE.md](./CLAUDE.md) for the complete architecture, security model, API reference, and build roadmap.

---

## License
MIT — free to use, fork, and build on.
