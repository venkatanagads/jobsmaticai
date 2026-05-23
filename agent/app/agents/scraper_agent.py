"""
ScraperAgent
=============
Owns: job discovery, Render URL pool rotation, JSearch caching.
Input:  list of active profile dicts
Output: list of new job listing dicts (deduplicated, filtered, saved to SQLite)

Responsibilities:
  - Check job cache before hitting the API (24h TTL)
  - Use least-used-first Render URL pool selection
  - Apply REMOTE_ONLY and VISA_SPONSORSHIP filters
  - Save new listings to SQLite job_listings table
  - Generate job summaries when JOB_SUMMARY_ENABLED=true
"""
from __future__ import annotations
from app.agents.base import SubAgent


class ScraperAgent(SubAgent):

    def __init__(self):
        super().__init__("ScraperAgent")

    async def run(self, profiles: list[dict]) -> list[dict]:
        """
        Discover new job listings for the given profiles.
        Returns only new (not-yet-applied) listings, saved to SQLite.
        """
        self._log_start(f"{len(profiles)} active profiles")
        from app.jobs.scraper import fetch_jobs
        try:
            jobs = await fetch_jobs(profiles=profiles)
            self._log_done(f"{len(jobs)} new listings")
            return jobs
        except Exception as e:
            self._log_error(e, "fetch_jobs")
            return []
