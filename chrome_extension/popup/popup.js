/**
 * JobsmaticAI Chrome Extension — Popup Script
 * Connects to the local agent at https://localhost:7432
 * All data stays local — extension is a thin UI over the agent API.
 */
const AGENT = "https://localhost:7432";
const DASH  = "https://app.jobsmaticai.com";

// ── Agent health check ────────────────────────────────────────────────────────
async function checkAgent() {
  try {
    const r = await fetch(`${AGENT}/health`, { signal: AbortSignal.timeout(3000) });
    if (r.ok) {
      document.getElementById("agent-dot").classList.add("on");
      document.getElementById("agent-status").textContent = "Agent running · Local & private";
      return true;
    }
  } catch {}
  document.getElementById("agent-status").textContent = "Agent offline — run start.sh to start it";
  return false;
}

// ── Detect job page from content script ──────────────────────────────────────
async function detectJob() {
  return new Promise(resolve => {
    chrome.tabs.query({ active: true, currentWindow: true }, tabs => {
      if (!tabs[0]) return resolve(null);
      chrome.tabs.sendMessage(tabs[0].id, { type: "GET_JOB_INFO" }, response => {
        if (chrome.runtime.lastError) return resolve(null);
        resolve(response);
      });
    });
  });
}

// ── Colour helper for scores ──────────────────────────────────────────────────
function scoreClass(n) {
  if (n === null || n === undefined || n === "—") return "";
  if (n >= 75) return "g";
  if (n >= 55) return "a";
  return "r";
}

// ── Render job info in popup ──────────────────────────────────────────────────
function showJob(job) {
  document.getElementById("loading").style.display   = "none";
  document.getElementById("no-job").style.display    = "none";
  document.getElementById("job-view").style.display  = "block";

  document.getElementById("job-title").textContent   = job.title   || "Unknown role";
  document.getElementById("job-company").textContent = job.company || "Unknown company";

  // Scores — loaded from agent if available, else placeholders
  if (job.matchScore !== undefined) {
    const el = document.getElementById("match-score");
    el.textContent = job.matchScore + "%";
    el.className = "sc-n " + scoreClass(job.matchScore);
  }
  if (job.atsScore !== undefined) {
    const el = document.getElementById("ats-score");
    el.textContent = job.atsScore + "%";
    el.className = "sc-n " + scoreClass(job.atsScore);
  }
  if (job.salaryMax) {
    document.getElementById("salary").textContent = Math.round(job.salaryMax / 1000) + "K";
  }

  // Gaps
  if (job.gaps && job.gaps.length) {
    document.getElementById("gaps-section").style.display = "block";
    const list = document.getElementById("gap-list");
    list.innerHTML = job.gaps.slice(0, 6).map(g =>
      `<div class="gap-item">
        <span class="badge ${g.type === 'required' ? 'req' : 'pref'}">${g.type}</span>
        <span>${g.skill}</span>
      </div>`
    ).join("");
  }
}

// ── Analyse button — call agent to score this specific job ────────────────────
async function analyseJob(jobInfo) {
  const btn = document.getElementById("btn-analyse");
  btn.textContent = "Analysing...";
  btn.disabled    = true;

  try {
    const jobPayload = {
      external_id:  jobInfo.url,
      title:        jobInfo.title,
      company:      jobInfo.company,
      url:          jobInfo.url,
      description:  jobInfo.description,
      platform:     jobInfo.platform,
    };

    // Trigger on-demand analysis via agent
    const r = await fetch(`${AGENT}/jobs/analyse`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(jobPayload),
    });

    if (r.ok) {
      const result = await r.json();
      showJob({ ...jobInfo, ...result });
    } else {
      btn.textContent = "Analyse this job";
    }
  } catch (e) {
    btn.textContent = "Agent not reachable";
  }
  btn.disabled = false;
}

// ── Queue job for the agent's daily pipeline ──────────────────────────────────
async function queueJob(jobInfo) {
  const btn = document.getElementById("btn-queue");
  btn.textContent = "Queuing...";
  btn.disabled    = true;

  try {
    const r = await fetch(`${AGENT}/jobs/queue`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(jobInfo),
    });
    if (r.ok) {
      btn.textContent = "✓ Queued for agent";
      btn.classList.remove("p");
      btn.style.background = "#1D9E75";
      btn.style.borderColor = "#1D9E75";
    } else {
      btn.textContent = "↗ Queue for agent";
    }
  } catch {
    btn.textContent = "Agent not reachable";
  }
  btn.disabled = false;
}

// ── Save settings to agent ────────────────────────────────────────────────────
async function saveSettings() {
  const stealth = document.getElementById("t-stealth").checked;
  const copilot = document.getElementById("t-copilot").checked;
  try {
    await fetch(`${AGENT}/settings/`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        stealth_mode: stealth,
        apply_mode:   copilot ? "copilot" : "autopilot",
      }),
    });
  } catch {}
}

// ── Load settings from agent ──────────────────────────────────────────────────
async function loadSettings() {
  try {
    const r = await fetch(`${AGENT}/settings/`);
    if (r.ok) {
      const s = await r.json();
      document.getElementById("t-stealth").checked = !!s.stealth_mode;
      document.getElementById("t-copilot").checked = s.apply_mode === "copilot";
    }
  } catch {}
}

// ── Init ──────────────────────────────────────────────────────────────────────
(async () => {
  const agentUp = await checkAgent();
  const jobInfo = await detectJob();

  if (!jobInfo || !jobInfo.title) {
    document.getElementById("loading").style.display = "none";
    document.getElementById("no-job").style.display  = "block";
    return;
  }

  showJob(jobInfo);
  if (agentUp) await loadSettings();

  // Button handlers
  document.getElementById("btn-analyse").addEventListener("click", () => analyseJob(jobInfo));
  document.getElementById("btn-queue").addEventListener("click",   () => queueJob(jobInfo));
  document.getElementById("btn-prep").addEventListener("click", () => {
    chrome.tabs.create({ url: `${DASH}/dashboard` });
  });
  document.getElementById("open-dash").addEventListener("click", () => {
    chrome.tabs.create({ url: `${DASH}/dashboard` });
  });
  document.getElementById("open-settings").addEventListener("click", () => {
    chrome.tabs.create({ url: `${DASH}/settings` });
  });
  document.getElementById("t-stealth").addEventListener("change", saveSettings);
  document.getElementById("t-copilot").addEventListener("change", saveSettings);
})();
