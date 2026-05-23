"""
SubAgent base class.
Imported by each individual agent module.
Kept separate from __init__.py to avoid circular imports.
"""
from __future__ import annotations
import logging
from abc import ABC, abstractmethod
from app.config import settings


class SubAgent(ABC):
    """
    Abstract base class for all JobsmaticAI subagents.
    """

    def __init__(self, name: str):
        self.name   = name
        self.log    = logging.getLogger(f"jobsmaticai.agent.{name.lower()}")
        self.config = settings

    @abstractmethod
    async def run(self, *args, **kwargs):
        ...

    def _log_start(self, context: str = ""):
        self.log.info(f"[{self.name}] starting{' — ' + context if context else ''}")

    def _log_done(self, context: str = ""):
        self.log.info(f"[{self.name}] done{' — ' + context if context else ''}")

    def _log_skip(self, reason: str):
        self.log.debug(f"[{self.name}] skip — {reason}")

    def _log_error(self, error: Exception, context: str = ""):
        self.log.error(f"[{self.name}] error{' in ' + context if context else ''}: {error}")
