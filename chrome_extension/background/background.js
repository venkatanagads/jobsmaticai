/**
 * JobsmaticAI Background Service Worker (Manifest V3)
 * Handles: agent health polling, notification on pipeline completion,
 *          message routing between popup and content scripts.
 */
const AGENT = "https://localhost:7432";

// ── Check agent status every 30 seconds ──────────────────────────────────────
async function pollAgentStatus() {
  try {
    const r = await fetch(`${AGENT}/health`, { signal: AbortSignal.timeout(3000) });
    if (r.ok) {
      const data = await r.json();
      // Store status for popup to read
      chrome.storage.local.set({
        agentOnline:  true,
        lastChecked:  new Date().toISOString(),
        agentVersion: data.version,
      });
      return true;
    }
  } catch {}
  chrome.storage.local.set({ agentOnline: false, lastChecked: new Date().toISOString() });
  return false;
}

// ── Notify user when pipeline completes ──────────────────────────────────────
async function checkForNewApplications() {
  try {
    // Get last known count from storage
    const stored = await chrome.storage.local.get("lastAppCount");
    const prev   = stored.lastAppCount || 0;

    const r = await fetch(`${AGENT}/dashboard/stats`, { signal: AbortSignal.timeout(5000) });
    if (!r.ok) return;
    const stats = await r.json();
    const current = stats.total_applications || 0;

    if (current > prev && prev > 0) {
      const newApps = current - prev;
      chrome.notifications.create({
        type:    "basic",
        iconUrl: "../icons/icon48.png",
        title:   "JobsmaticAI — Pipeline complete",
        message: `${newApps} new application${newApps > 1 ? 's' : ''} submitted. ATS avg: ${stats.avg_ats_score || 0}%`,
      });
    }
    chrome.storage.local.set({ lastAppCount: current });
  } catch {}
}

// ── Message handler ───────────────────────────────────────────────────────────
chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
  if (request.type === "OPEN_POPUP") {
    // Content script badge click — open popup programmatically
    chrome.action.openPopup();
  }
  if (request.type === "GET_AGENT_STATUS") {
    chrome.storage.local.get(["agentOnline", "lastChecked"], sendResponse);
    return true;
  }
});

// ── Extension installed / updated ─────────────────────────────────────────────
chrome.runtime.onInstalled.addListener(details => {
  if (details.reason === "install") {
    chrome.tabs.create({ url: "https://app.jobsmaticai.com/onboarding" });
  }
  // Set up alarms for polling
  chrome.alarms.create("pollAgent",  { periodInMinutes: 0.5 });  // every 30s
  chrome.alarms.create("checkApps",  { periodInMinutes: 5 });    // every 5 min
});

// ── Alarm handler ─────────────────────────────────────────────────────────────
chrome.alarms.onAlarm.addListener(alarm => {
  if (alarm.name === "pollAgent") pollAgentStatus();
  if (alarm.name === "checkApps") checkForNewApplications();
});

// Initial check on startup
pollAgentStatus();
