"""
PrepAgent
==========
Owns: FAANG-specific interview question generation, company knowledge
      base datapoints.
Input:  job dict + tailored resume text
Output: prep dict with interview_questions and kb_datapoints

Runs concurrently with TailorAgent's cover letter generation
via asyncio.gather() in runner.py — zero extra wall-clock time.
"""
from __future__ import annotations
from app.agents.base import SubAgent


class PrepAgent(SubAgent):

    def __init__(self):
        super().__init__("PrepAgent")

    async def run(self, job: dict, tailored_resume: str) -> dict:
        """
        Generate FAANG-specific interview prep for one job.
        Returns dict with interview_questions and kb_datapoints.
        Falls back to empty lists on failure — never blocks the pipeline.
        """
        self._log_start(f"{job.get('title')} @ {job.get('company')}")
        from app.ai.pipeline import generate_interview_prep
        try:
            result = await generate_interview_prep(job, tailored_resume)
            self._log_done(
                f"{len(result.get('interview_questions', []))} questions, "
                f"{len(result.get('kb_datapoints', []))} KB points"
            )
            return result
        except Exception as e:
            self._log_error(e)
            return {"interview_questions": [], "kb_datapoints": []}
