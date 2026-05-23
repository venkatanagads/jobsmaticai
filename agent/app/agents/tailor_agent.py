"""
TailorAgent
============
Owns: resume tailoring, ATS keyword scoring, cover letter generation,
      profile blending decisions, job summary generation.
Input:  one job dict + list of profile dicts + min_score threshold
Output: tailored result dict or None (below threshold)

This agent is called by:
  - runner.py (single-LLM path)
  - dual_pipeline.py (with model_override for parallel processing)

The model_override parameter allows dual_pipeline.py to pass a specific
Ollama model name without touching config — the agent uses it just for
that one call, then reverts. Thread-safe for asyncio.
"""
from __future__ import annotations
from typing import Optional
from app.agents.base import SubAgent


class TailorAgent(SubAgent):

    def __init__(self):
        super().__init__("TailorAgent")

    async def run(
        self,
        job: dict,
        profiles: list[dict],
        min_score: float,
        model_override: Optional[str] = None,
    ) -> Optional[dict]:
        """
        Tailor resume for one job against active profiles.

        model_override: if set, this specific Ollama model is used
          instead of the configured default. Used by dual_pipeline.py
          to route half the jobs to the secondary LLM.

        Returns None if match score is below min_score.
        Returns a result dict containing:
          tailored_resume, cover_letter, ats_score, ats_keywords,
          match_score, gaps, changes_log, profiles_used, blend_type
        """
        self._log_start(f"{job.get('title')} @ {job.get('company')}")

        import asyncio
        import json
        from app.ai.pipeline import (
            tailor_resume, blend_profiles, generate_cover_letter,
            compute_ats_score, _parse_json, _LOCAL_SYSTEM_PROMPTS
        )

        try:
            # ── Step 1: tailor or blend ────────────────────────────────────
            if model_override:
                result, profile_text = await self._tailor_with_model(
                    job, profiles, model_override
                )
            else:
                if len(profiles) == 1:
                    result       = await tailor_resume(profiles[0]["parsed_text"], job)
                    result["profiles_used"] = [profiles[0]["id"]]
                    result["blend_type"]    = "single"
                    profile_text = profiles[0]["parsed_text"]
                else:
                    result       = await blend_profiles(profiles, job)
                    result["match_score"] = result.pop("overall_match_score", 0)
                    profile_text = " ".join(p["parsed_text"][:500] for p in profiles)

            # ── Step 2: threshold check ────────────────────────────────────
            if result.get("match_score", 0) < min_score:
                self._log_skip(
                    f"score {result.get('match_score')} < {min_score} "
                    f"for {job.get('title')} @ {job.get('company')}"
                )
                return None

            tailored_text = "\n".join(result.get("tailored_bullets", []))

            # ── Step 3: cover letter (concurrent with prep in runner) ──────
            cover_letter = await generate_cover_letter(profile_text, job, tailored_text)

            # ── Step 4: ATS score (pure Python — instant, no AI call) ──────
            ats = compute_ats_score(job.get("description", ""), tailored_text)

            self._log_done(
                f"match:{result.get('match_score')}% "
                f"ats:{ats['ats_score']}% "
                f"model:{model_override or self.config.OLLAMA_MODEL}"
            )

            return {
                **result,
                "tailored_resume": tailored_text,
                "cover_letter":    cover_letter,
                "ats_score":       ats["ats_score"],
                "ats_keywords":    json.dumps(ats),
            }

        except Exception as e:
            self._log_error(e, f"{job.get('title')} @ {job.get('company')}")
            return None

    async def _tailor_with_model(
        self,
        job: dict,
        profiles: list[dict],
        model_name: str,
    ) -> tuple[dict, str]:
        """
        Tailor resume using a specific Ollama model (dual-LLM path).
        Makes the Ollama call directly with the overridden model name
        without touching the global config.
        """
        import httpx
        from app.ai.pipeline import _parse_json, _LOCAL_SYSTEM_PROMPTS

        async def _call(prompt: str, task: str) -> str:
            system  = _LOCAL_SYSTEM_PROMPTS.get(task, "Return JSON only.")
            payload = {
                "model":   model_name,
                "prompt":  prompt,
                "system":  system,
                "stream":  False,
                "format":  "json",
                "options": {"temperature": 0.3, "num_predict": 2048},
            }
            async with httpx.AsyncClient(timeout=self.config.OLLAMA_TIMEOUT) as client:
                r = await client.post(
                    f"{self.config.OLLAMA_HOST}/api/generate", json=payload
                )
                r.raise_for_status()
                return r.json()["response"]

        if len(profiles) == 1:
            prompt = (
                f"JOB TITLE: {job['title']}\nCOMPANY: {job['company']}\n"
                f"JOB DESCRIPTION:\n{job['description'][:2000]}\n"
                f"CANDIDATE RESUME:\n{profiles[0]['parsed_text'][:2000]}\nReturn JSON only."
            )
            result       = _parse_json(await _call(prompt, "tailor"))
            result["profiles_used"] = [profiles[0]["id"]]
            result["blend_type"]    = "single"
            profile_text = profiles[0]["parsed_text"]
        else:
            profiles_text = "\n\n---\n\n".join(
                f"PROFILE ROLE: {p['role_name']}\n{p['parsed_text'][:1500]}"
                for p in profiles
            )
            prompt = (
                f"JOB: {job['title']} at {job['company']}\n"
                f"JOB DESCRIPTION:\n{job['description'][:2000]}\n"
                f"CANDIDATE PROFILES:\n{profiles_text}\nReturn JSON only."
            )
            result       = _parse_json(await _call(prompt, "blend"))
            result["match_score"] = result.pop("overall_match_score", 0)
            profile_text = " ".join(p["parsed_text"][:500] for p in profiles)

        return result, profile_text
