"""
TrackAgent
===========
Owns: SQLite application record persistence, PDF export (resume + study
      guide), desktop notifications, email digest data collection.
Input:  complete application record dict + job dict + apply result
Output: saved application ID (str)

This is the final stage in the pipeline — it runs after all other
agents have completed for one job. It never raises exceptions that
would block the pipeline; it logs errors and returns None on failure.
"""
from __future__ import annotations
import json
import uuid
from typing import Optional
from app.agents.base import SubAgent


class TrackAgent(SubAgent):

    def __init__(self):
        super().__init__("TrackAgent")

    async def run(
        self,
        job: dict,
        tailored: dict,
        prep: dict,
        apply_result: dict,
    ) -> Optional[str]:
        """
        Persist the full application record to SQLite.
        Generates tailored resume PDF and interview guide PDF.
        Returns the application ID or None on failure.

        tailored:     output from TailorAgent.run()
        prep:         output from PrepAgent.run()
        apply_result: output from ApplyAgent.run()
        """
        self._log_start(f"{job.get('title')} @ {job.get('company')}")

        try:
            from app.db.database import get_db
            from app.export.pdf_export import (
                generate_tailored_pdf,
                generate_interview_guide_pdf,
            )

            app_id  = str(uuid.uuid4())
            status  = self._resolve_status(apply_result)
            error   = apply_result.get("error")

            # Build combined record for PDF generation
            app_record = {
                "id":              app_id,
                "tailored_resume": tailored.get("tailored_resume", ""),
                "cover_letter":    tailored.get("cover_letter", ""),
                "ats_score":       tailored.get("ats_score", 0),
                "ats_keywords":    tailored.get("ats_keywords", "{}"),
                "match_score":     tailored.get("match_score", 0),
                "req_gaps":        json.dumps(tailored.get("gaps", [])),
                "interview_qs":    json.dumps(prep.get("interview_questions", [])),
                "kb_datapoints":   json.dumps(prep.get("kb_datapoints", [])),
            }

            # Generate PDFs concurrently
            import asyncio
            pdf_path, guide_path = await asyncio.gather(
                generate_tailored_pdf(app_record, job),
                generate_interview_guide_pdf(app_record, job),
            )

            # Persist to SQLite
            async with await get_db() as db:
                await db.execute("""
                    INSERT INTO applications(
                        id, job_listing_id, profiles_used, blend_type,
                        match_score, ats_score, ats_keywords,
                        tailored_resume, cover_letter, tailored_pdf,
                        req_gaps, bullet_changes, interview_qs, kb_datapoints,
                        status, apply_error, applied_at
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,datetime('now'))
                """, (
                    app_id,
                    job["id"],
                    json.dumps(tailored.get("profiles_used", [])),
                    tailored.get("blend_type", "single"),
                    tailored.get("match_score", 0),
                    tailored.get("ats_score", 0),
                    tailored.get("ats_keywords", "{}"),
                    tailored.get("tailored_resume", ""),
                    tailored.get("cover_letter", ""),
                    pdf_path or "",
                    json.dumps(tailored.get("gaps", [])),
                    json.dumps(tailored.get("changes_log", [])),
                    json.dumps(prep.get("interview_questions", [])),
                    json.dumps(prep.get("kb_datapoints", [])),
                    status,
                    error,
                ))
                await db.commit()

            self._log_done(f"app_id={app_id} status={status}")
            return app_id

        except Exception as e:
            self._log_error(e, "persist")
            return None

    @staticmethod
    def _resolve_status(apply_result: dict) -> str:
        """Map apply result to the correct application status."""
        if apply_result.get("success"):
            return "submitted"
        status = apply_result.get("status", "pending")
        # Copilot mode — queued for user approval
        if status == "ready":
            return "ready"
        # Auto-apply off — mark as pending for manual review
        if status == "manual_required":
            return "pending"
        return status
