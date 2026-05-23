"""
SubAgent registry — imports all agents for use by runner.py
"""
from app.agents.base          import SubAgent
from app.agents.scraper_agent import ScraperAgent
from app.agents.tailor_agent  import TailorAgent
from app.agents.prep_agent    import PrepAgent
from app.agents.apply_agent   import ApplyAgent
from app.agents.track_agent   import TrackAgent

__all__ = [
    "SubAgent",
    "ScraperAgent",
    "TailorAgent",
    "PrepAgent",
    "ApplyAgent",
    "TrackAgent",
]
