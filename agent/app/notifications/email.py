"""
Email notifications — agent side.
The agent holds NO email credentials.
When EMAIL_PROVIDER=log (default): writes to agent log only. $0. Nothing sent.
When EMAIL_PROVIDER=resend|smtp: calls api.jobsmaticai.com/email/send.
  The cloud API holds the Resend key and SMTP credentials.
  The agent sends only: recipient, subject, body text.
"""
import logging
from datetime import date
from app.config import settings

log = logging.getLogger("jobsmaticai.email")


async def send_daily_digest(to_email: str, stats: dict):
    subject = (f"JobsmaticAI — {stats.get('applied', 0)} applications sent today "
               f"({date.today().strftime('%b %d')})")
    body = _build_digest_body(stats)
    await _send(to_email, subject, body)


async def send_install_confirmation(to_email: str):
    await _send(
        to_email,
        "Your JobsmaticAI agent is running",
        "Your local agent is installed and running.\n\n"
        "Upload your resume at https://app.jobsmaticai.com to start applying.\n\n"
        "— JobsmaticAI",
    )


async def send_error_alert(to_email: str, error: str):
    await _send(to_email, "JobsmaticAI — pipeline error", f"An error occurred:\n\n{error}")


async def _send(to: str, subject: str, body: str):
    """
    Route email based on EMAIL_PROVIDER config.
    'log' (default): write to agent log only — no credentials needed.
    'resend'|'smtp': call cloud API proxy — no credentials on agent.
    """
    if settings.EMAIL_PROVIDER == "log":
        log.info(f"[EMAIL LOG] To: {to} | Subject: {subject}")
        log.debug(f"[EMAIL BODY]\n{body}")
        return

    # Cloud proxy call — agent sends content only, no keys
    try:
        import httpx
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.post(
                f"{settings.API_URL}/email/send",
                json={
                    "to":       to,
                    "subject":  subject,
                    "body":     body,
                    "provider": settings.EMAIL_PROVIDER,
                },
            )
            if r.ok:
                log.info(f"Email sent via cloud proxy to {to}")
            else:
                log.warning(f"Email proxy returned {r.status_code}: {r.text}")
    except Exception as e:
        log.error(f"Email proxy call failed: {e}")


def _build_digest_body(stats: dict) -> str:
    lines = [
        "JobsmaticAI — Daily Digest",
        "=" * 32,
        f"Applications submitted: {stats.get('applied', 0)}",
        f"Jobs skipped (below threshold): {stats.get('skipped', 0)}",
        f"Errors: {stats.get('errors', 0)}",
    ]
    if stats.get("top_companies"):
        lines.append(f"\nTop companies: {', '.join(stats['top_companies'][:5])}")
    if stats.get("top_roles"):
        lines.append(f"Top roles: {', '.join(stats['top_roles'][:5])}")
    lines += ["", "View full results at https://app.jobsmaticai.com", "", "— JobsmaticAI"]
    return "\n".join(lines)
