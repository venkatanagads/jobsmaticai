# JobsmaticAI Chrome Extension

## What it does

The extension is a **thin UI layer** over your local JobsmaticAI agent. It:

- Detects job listings on LinkedIn, Indeed, Glassdoor, Greenhouse, Lever, Workday
- Shows AI match score, ATS score, and salary range inline
- Lets you queue any job for the agent's pipeline with one click
- Shows skill gaps detected for the current role
- Exposes Stealth mode and Copilot mode toggles
- Notifies you when the daily pipeline completes

**All data stays local.** The extension talks to `https://localhost:7432` (your agent) — not to any cloud server.

---

## Install (Developer Mode — while in beta)

Chrome Web Store submission happens after Phase 4 launch. Until then, install in developer mode:

1. Download or clone the `chrome_extension/` folder
2. Open Chrome → go to `chrome://extensions`
3. Enable **Developer mode** (top right toggle)
4. Click **Load unpacked**
5. Select the `chrome_extension/` folder
6. The JobsmaticAI icon will appear in your toolbar

**Prerequisite:** Your local agent must be running (`bash ~/.jobsmaticai/start.sh`)

---

## What each file does

| File | Purpose |
|------|---------|
| `manifest.json` | Extension config — permissions, icon, content script rules |
| `popup/popup.html` | The 340px popup UI that opens when you click the icon |
| `popup/popup.js` | Connects popup to local agent API. Reads agent status, scores, settings |
| `content/content.js` | Injected into job pages. Extracts title, company, description from DOM |
| `content/content.css` | Minimal styles for the injected badge |
| `background/background.js` | Service worker. Polls agent health, sends notifications on completion |
| `icons/` | Extension icons (16, 32, 48, 128px — add PNG files here) |

---

## Supported job platforms

| Platform | Job detection | Autofill | Notes |
|----------|--------------|----------|-------|
| LinkedIn | ✓ | Via agent Playwright | Easy Apply via agent |
| Indeed | ✓ | Via agent Playwright | Quick Apply via agent |
| Glassdoor | ✓ | Partial | Manual apply + queue |
| Greenhouse | ✓ | Via agent Playwright | Full ATS support |
| Lever | ✓ | Via agent Playwright | Full ATS support |
| Workday | ✓ | Via agent Playwright | Complex forms — agent handles |
| Dice | — | Via agent | Agent discovers via JSearch |

---

## Chrome Web Store submission checklist (when ready)

- [ ] Add real 128x128 icon (PNG, no alpha issues)
- [ ] Write store description (140 char + full)
- [ ] Take 5 screenshots (1280x800 or 640x400)
- [ ] Record a 30-second demo video
- [ ] Privacy policy URL pointing to jobsmaticai.com/privacy
- [ ] Pay $5 developer registration fee (one-time)
- [ ] Submit for review (~3-7 business days)

---

## Architecture note

The extension **does not replace the local agent** — it is a convenience UI on top of it.
The agent still handles all the heavy work: AI tailoring, Playwright automation, SQLite storage.
The extension is just a way to interact with the agent from any job page without opening the dashboard.
