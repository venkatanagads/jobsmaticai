/**
 * JobsmaticAI Content Script
 * Injected into job listing pages on LinkedIn, Indeed, Glassdoor, Greenhouse, Lever, Workday.
 * Extracts job title, company, description, and URL from the DOM.
 * Sends data to popup via chrome.runtime.onMessage.
 * No data sent to any server — purely local extraction.
 */

// ── Platform-specific extractors ──────────────────────────────────────────────
const EXTRACTORS = {
  linkedin: {
    title:       '.job-details-jobs-unified-top-card__job-title h1',
    company:     '.job-details-jobs-unified-top-card__company-name a',
    description: '.jobs-description__content',
  },
  indeed: {
    title:       '[data-testid="jobsearch-JobInfoHeader-title"]',
    company:     '[data-testid="inlineHeader-companyName"] span',
    description: '#jobDescriptionText',
  },
  glassdoor: {
    title:       '[data-test="job-title"]',
    company:     '[data-test="employer-name"]',
    description: '[data-test="jobDescriptionContent"]',
  },
  greenhouse: {
    title:       '.app-title',
    company:     '.company-name',
    description: '#content',
  },
  lever: {
    title:       '.posting-headline h2',
    company:     '.main-header-logo',
    description: '.section-wrapper',
  },
  workday: {
    title:       '[data-automation-id="jobPostingHeader"]',
    company:     '[data-automation-id="jobPostingCompanyName"]',
    description: '[data-automation-id="jobPostingDescription"]',
  },
};

function detectPlatform(url) {
  if (url.includes("linkedin.com"))  return "linkedin";
  if (url.includes("indeed.com"))    return "indeed";
  if (url.includes("glassdoor.com")) return "glassdoor";
  if (url.includes("greenhouse.io")) return "greenhouse";
  if (url.includes("lever.co"))      return "lever";
  if (url.includes("workday.com"))   return "workday";
  return null;
}

function getText(selector) {
  const el = document.querySelector(selector);
  return el ? el.innerText.trim() : null;
}

function extractJobInfo() {
  const url      = window.location.href;
  const platform = detectPlatform(url);
  if (!platform) return null;

  const selectors = EXTRACTORS[platform];
  const title     = getText(selectors.title);
  const company   = getText(selectors.company);
  const desc      = getText(selectors.description);

  if (!title) return null;  // Not a job listing page

  return {
    title,
    company:     company || "Unknown company",
    description: desc    || "",
    url,
    platform,
    detectedAt:  new Date().toISOString(),
  };
}

// ── Listen for popup message ──────────────────────────────────────────────────
chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
  if (request.type === "GET_JOB_INFO") {
    sendResponse(extractJobInfo());
  }
  return true;
});

// ── Inject subtle JobsmaticAI badge on job pages ──────────────────────────────
function injectBadge() {
  if (document.getElementById("jmai-badge")) return;
  const info = extractJobInfo();
  if (!info) return;

  const badge       = document.createElement("div");
  badge.id          = "jmai-badge";
  badge.style.cssText = `
    position: fixed; bottom: 20px; right: 20px; z-index: 9999;
    background: #1a5276; color: white; padding: 8px 14px;
    border-radius: 20px; font-size: 12px; font-family: sans-serif;
    cursor: pointer; box-shadow: 0 2px 8px rgba(0,0,0,0.2);
    display: flex; align-items: center; gap: 6px;
  `;
  badge.innerHTML = `<svg width="14" height="14" viewBox="0 0 14 14" fill="none">
    <rect width="14" height="14" rx="4" fill="white" fill-opacity="0.2"/>
    <path d="M7 3L9 6H5L7 3Z" fill="white"/>
    <rect x="5" y="7" width="4" height="4" rx="0.5" fill="white"/>
  </svg> JobsmaticAI`;
  badge.title = "Click to open JobsmaticAI";
  badge.addEventListener("click", () => {
    chrome.runtime.sendMessage({ type: "OPEN_POPUP" });
  });
  document.body.appendChild(badge);
}

// Run badge injection after page loads
if (document.readyState === "complete") {
  injectBadge();
} else {
  window.addEventListener("load", injectBadge);
}
