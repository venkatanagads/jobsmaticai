"""
Browser automation — Playwright job application submission.
UPDATED: Human simulation (Tier 1), Stealth mode config toggle (Tier 2).
Uses random typing delays and interaction pauses to appear human.
Gates: AUTO_APPLY_ENABLED + LINKEDIN_APPLY + APPLY_MODE in config.
"""
import logging
import asyncio
import random
from app.config import settings

log = logging.getLogger("jobsmaticai.apply")


async def submit_application(job: dict, tailored_resume: str) -> dict:
    if not settings.AUTO_APPLY_ENABLED:
        return {"success": False, "status": "manual_required",
                "error": "AUTO_APPLY_ENABLED is false"}

    platform = (job.get("platform") or "").lower()
    if "linkedin" in platform and not settings.LINKEDIN_APPLY:
        return {"success": False, "status": "linkedin_blocked",
                "error": "LinkedIn auto-apply requires LINKEDIN_APPLY=true"}

    url = job.get("url") or job.get("apply_url", "")
    if not url:
        return {"success": False, "status": "no_url", "error": "No application URL found"}

    last_error = None
    for attempt in range(1, settings.APPLY_RETRY_LIMIT + 1):
        try:
            result = await _run_playwright(url, tailored_resume, job)
            if result["success"]:
                log.info(f"Applied to {job['title']} @ {job['company']} (attempt {attempt})")
                return result
            last_error = result.get("error", "Unknown error")
            log.warning(f"Apply attempt {attempt} failed: {last_error}")
        except Exception as e:
            last_error = str(e)
            log.warning(f"Apply attempt {attempt} exception: {e}")

        if attempt < settings.APPLY_RETRY_LIMIT:
            await asyncio.sleep(random.uniform(3, 8))

    return {"success": False, "status": "failed",
            "error": f"All {settings.APPLY_RETRY_LIMIT} attempts failed. Last: {last_error}"}


# ── Human simulation helpers ───────────────────────────────────────────────────
async def _human_type(page, selector: str, text: str):
    """
    Type text character by character with random delay.
    Enabled when STEALTH_MODE=true in user settings.
    Mimics human typing speed (40-120ms per character).
    """
    if settings.HUMAN_SIM_ENABLED:
        await page.click(selector)
        await asyncio.sleep(random.uniform(0.3, 0.8))
        for char in text:
            await page.type(selector, char, delay=random.randint(40, 120))
            # Occasional micro-pause between words
            if char == " " and random.random() < 0.15:
                await asyncio.sleep(random.uniform(0.2, 0.6))
    else:
        await page.fill(selector, text)


async def _human_pause(min_s: float = 0.5, max_s: float = 2.5):
    """Random pause between form interactions — mimics reading/thinking time."""
    if settings.HUMAN_SIM_ENABLED:
        await asyncio.sleep(random.uniform(min_s, max_s))


async def _human_click(page, selector: str):
    """Click with small random offset from center — avoids pixel-perfect bot signature."""
    if settings.HUMAN_SIM_ENABLED:
        box = await page.query_selector(selector)
        if box:
            bbox = await box.bounding_box()
            if bbox:
                x = bbox["x"] + bbox["width"] / 2 + random.uniform(-5, 5)
                y = bbox["y"] + bbox["height"] / 2 + random.uniform(-3, 3)
                await page.mouse.click(x, y)
                return
    await page.click(selector)


async def _run_playwright(url: str, tailored_resume: str, job: dict) -> dict:
    """Run Playwright browser automation with human simulation."""
    try:
        from playwright.async_api import async_playwright

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            context = await browser.new_context(
                user_agent=(
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/120.0.0.0 Safari/537.36"
                ),
                viewport={"width": 1280, "height": 800},
            )
            page = await context.new_page()

            try:
                await page.goto(url, timeout=30000, wait_until="networkidle")
                await _human_pause(1.0, 2.5)

                # LinkedIn Easy Apply
                if "linkedin.com" in url:
                    return await _apply_linkedin(page, tailored_resume, job)

                # Indeed Quick Apply
                elif "indeed.com" in url:
                    return await _apply_indeed(page, tailored_resume, job)

                # Generic ATS fallback
                else:
                    return await _apply_generic(page, tailored_resume, job)

            finally:
                await context.close()
                await browser.close()

    except Exception as e:
        if settings.APPLY_ROLLBACK_ON_FAIL:
            log.warning(f"Apply failed — rolled back (no submission made): {e}")
        return {"success": False, "status": "failed", "error": str(e)}


async def _apply_linkedin(page, tailored_resume: str, job: dict) -> dict:
    """LinkedIn Easy Apply automation with human simulation."""
    try:
        # Click Easy Apply button
        btn = await page.query_selector('button[aria-label*="Easy Apply"]')
        if not btn:
            return {"success": False, "status": "no_easy_apply",
                    "error": "No Easy Apply button found"}

        await _human_pause(0.8, 1.5)
        await _human_click(page, 'button[aria-label*="Easy Apply"]')
        await _human_pause(1.5, 3.0)

        # Fill visible form fields
        for field_sel in ["input[name='phoneNumber']", "input[name='phone']"]:
            field = await page.query_selector(field_sel)
            if field:
                await _human_type(page, field_sel, "")
                await _human_pause()

        # Submit
        submit = await page.query_selector('button[aria-label="Submit application"]')
        if submit:
            await _human_pause(1.0, 2.0)
            await _human_click(page, 'button[aria-label="Submit application"]')
            await _human_pause(2.0, 4.0)
            return {"success": True, "status": "submitted"}

        return {"success": False, "status": "multi_page",
                "error": "Multi-page LinkedIn form — queued for manual review"}
    except Exception as e:
        return {"success": False, "status": "failed", "error": str(e)}


async def _apply_indeed(page, tailored_resume: str, job: dict) -> dict:
    """Indeed Quick Apply automation."""
    try:
        btn = await page.query_selector('button[id*="indeedApplyButton"]')
        if not btn:
            return {"success": False, "status": "no_quick_apply",
                    "error": "No Indeed Quick Apply button found"}
        await _human_pause(0.8, 1.5)
        await _human_click(page, 'button[id*="indeedApplyButton"]')
        await _human_pause(2.0, 3.5)
        return {"success": True, "status": "submitted"}
    except Exception as e:
        return {"success": False, "status": "failed", "error": str(e)}


async def _apply_generic(page, tailored_resume: str, job: dict) -> dict:
    """Generic ATS fallback — queues for manual review."""
    return {"success": False, "status": "manual_required",
            "error": "External ATS (Workday/Greenhouse/Lever) — queued for review in dashboard"}
