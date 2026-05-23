"""
ApplyAgent
===========
Owns: Playwright browser automation, human simulation (stealth mode),
      LinkedIn Easy Apply, Indeed Quick Apply, retry logic, rollback.
Input:  job dict + tailored resume text
Output: apply result dict {success, status, error}

Only called when AUTO_APPLY_ENABLED=true.
In Copilot mode, the application is saved as status='ready' and
this agent is NOT called — the user approves from the dashboard.
"""
from __future__ import annotations
from app.agents.base import SubAgent


class ApplyAgent(SubAgent):

    def __init__(self):
        super().__init__("ApplyAgent")

    async def run(self, job: dict, tailored_resume: str) -> dict:
        """
        Submit one job application via Playwright.
        Returns {success: bool, status: str, error: str|None}
        """
        if not self.config.AUTO_APPLY_ENABLED:
            self._log_skip("AUTO_APPLY_ENABLED=false")
            return {"success": False, "status": "manual_required", "error": None}

        if self.config.APPLY_MODE == "copilot":
            self._log_skip("APPLY_MODE=copilot — user approves from dashboard")
            return {"success": False, "status": "ready", "error": None}

        self._log_start(f"{job.get('title')} @ {job.get('company')}")
        from app.automation.apply import submit_application
        try:
            result = await submit_application(job, tailored_resume)
            status = "submitted" if result.get("success") else result.get("status", "failed")
            self._log_done(f"status={status}")
            return result
        except Exception as e:
            self._log_error(e)
            return {"success": False, "status": "failed", "error": str(e)}
