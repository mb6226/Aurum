"""Aurum specialist-agent contracts and collaboration primitives."""

from aurum.agents.catalog import AGENT_CATALOG
from aurum.agents.contracts import AgentAnalysis, EvidenceItem, PeerReview, ResearchTask
from aurum.agents.deliberation import summarize_consensus

__all__ = [
    "AGENT_CATALOG",
    "AgentAnalysis",
    "EvidenceItem",
    "PeerReview",
    "ResearchTask",
    "summarize_consensus",
]
