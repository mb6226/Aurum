"""Typed, auditable contracts shared by Aurum specialist agents."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ResearchPhase(StrEnum):
    INTELLIGENCE = "phase_a"
    QUANTITATIVE = "phase_b"
    INVESTMENT = "phase_c"


class Stance(StrEnum):
    BULLISH = "bullish"
    BEARISH = "bearish"
    NEUTRAL = "neutral"
    MIXED = "mixed"
    INSUFFICIENT_DATA = "insufficient_data"


class ReviewVerdict(StrEnum):
    ACCEPT = "accept"
    CHALLENGE = "challenge"
    REQUEST_EVIDENCE = "request_evidence"
    BLOCK = "block"


class ResearchTask(StrictModel):
    task_id: str
    phase: ResearchPhase
    objective: str
    market: str | None = None
    horizon: str | None = None
    context_refs: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class EvidenceItem(StrictModel):
    evidence_id: str
    source: str
    claim: str
    observed_at: datetime | None = None
    available_at: datetime
    data_ref: str | None = None
    methodology: str | None = None

    @model_validator(mode="after")
    def availability_not_before_observation(self) -> EvidenceItem:
        if self.observed_at and self.available_at < self.observed_at:
            raise ValueError("available_at cannot be earlier than observed_at")
        return self


class AgentFinding(StrictModel):
    finding_id: str
    statement: str
    stance: Stance = Stance.NEUTRAL
    evidence_ids: list[str] = Field(default_factory=list)
    caveats: list[str] = Field(default_factory=list)


class AgentAnalysis(StrictModel):
    task_id: str
    agent_id: str
    agent_name: str
    phase: ResearchPhase
    market: str | None = None
    stance: Stance
    summary: str
    findings: list[AgentFinding] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    limitations: list[str] = Field(default_factory=list)
    model_version: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class PeerReview(StrictModel):
    task_id: str
    reviewer_agent_id: str
    target_agent_id: str
    verdict: ReviewVerdict
    rationale: str
    concerns: list[str] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)
    counter_evidence_ids: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @model_validator(mode="after")
    def reviewer_must_be_independent(self) -> PeerReview:
        if self.reviewer_agent_id == self.target_agent_id:
            raise ValueError("An agent cannot peer-review its own analysis")
        return self


class Rebuttal(StrictModel):
    task_id: str
    agent_id: str
    review_agent_id: str
    response: str
    added_evidence: list[EvidenceItem] = Field(default_factory=list)
    accepted_concerns: list[str] = Field(default_factory=list)
    unresolved_concerns: list[str] = Field(default_factory=list)


class DebateRound(StrictModel):
    task_id: str
    round_number: int = Field(ge=1)
    analyses: list[AgentAnalysis]
    reviews: list[PeerReview] = Field(default_factory=list)
    rebuttals: list[Rebuttal] = Field(default_factory=list)
    opened_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    closed_at: datetime | None = None


class ConsensusSummary(StrictModel):
    task_id: str
    participating_agents: list[str]
    stance_counts: dict[str, int]
    leading_stance: Stance | None = None
    agreement_ratio: float = Field(ge=0.0, le=1.0)
    contested: bool
    dissenting_agents: list[str] = Field(default_factory=list)
    blocking_reviews: list[str] = Field(default_factory=list)
    caveat: str = (
        "Agent agreement summarizes positions; it does not establish factual correctness."
    )


class SupervisorDecision(StrictModel):
    task_id: str
    decision: str
    rationale: str
    unresolved_disagreements: list[str] = Field(default_factory=list)
    evidence_refs: list[str] = Field(default_factory=list)
    requires_human_review: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)
