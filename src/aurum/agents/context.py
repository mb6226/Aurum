"""Evidence-first News and Macro specialists for Phase A."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from pydantic import Field

from aurum.agents.contracts import (
    AgentAnalysis,
    AgentFinding,
    EvidenceItem,
    PeerReview,
    ResearchPhase,
    ResearchTask,
    ReviewVerdict,
    Stance,
    StrictModel,
)


class NewsRecord(StrictModel):
    """A source-attributed news item; no sentiment or market impact is assumed."""

    item_id: str
    source: str
    headline: str
    summary: str
    published_at: datetime
    retrieved_at: datetime
    url: str | None = None
    markets: list[str] = Field(default_factory=list)


class MacroRecord(StrictModel):
    """A point-in-time macro observation with explicit period and provenance."""

    observation_id: str
    series: str
    value: float
    unit: str
    period: str
    source: str
    observed_at: datetime
    available_at: datetime
    markets: list[str] = Field(default_factory=list)


class NewsProvider(Protocol):
    def fetch(self, market: str) -> list[NewsRecord]: ...


class MacroProvider(Protocol):
    def fetch(self, market: str) -> list[MacroRecord]: ...


class _EvidenceAgent:
    async def review(self, task: ResearchTask, target: AgentAnalysis) -> PeerReview:
        known = {item.evidence_id for item in target.evidence}
        dangling = sorted(
            {
                ref
                for finding in target.findings
                for ref in finding.evidence_ids
                if ref not in known
            }
        )
        return PeerReview(
            task_id=task.task_id,
            reviewer_agent_id=self.agent_id,
            target_agent_id=target.agent_id,
            verdict=ReviewVerdict.REQUEST_EVIDENCE if dangling else ReviewVerdict.ACCEPT,
            rationale=(
                "Finding references are not backed by evidence in the analysis."
                if dangling
                else "All finding evidence references resolve within the analysis."
            ),
            missing_evidence=dangling,
        )


class NewsAgent(_EvidenceAgent):
    """Summarize sourced headlines and preserve publication/retrieval timestamps."""

    agent_id = "news"
    agent_name = "News Agent"

    def __init__(self, provider: NewsProvider) -> None:
        self.provider = provider

    async def analyze(self, task: ResearchTask) -> AgentAnalysis:
        if not task.market:
            raise ValueError("News Agent requires task.market")
        records = self.provider.fetch(task.market)
        evidence = [
            EvidenceItem(
                evidence_id=f"news:{record.item_id}",
                source=record.source,
                claim=f"{record.headline}: {record.summary}",
                observed_at=record.published_at,
                available_at=record.retrieved_at,
                data_ref=record.url,
                methodology="Source-attributed news record; no inferred market direction.",
            )
            for record in records
        ]
        stance = Stance.NEUTRAL if records else Stance.INSUFFICIENT_DATA
        summary = (
            f"Collected {len(records)} source-attributed news item(s) for {task.market.upper()}. "
            "Directional market impact has not been inferred."
        )
        return AgentAnalysis(
            task_id=task.task_id,
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            phase=ResearchPhase.INTELLIGENCE,
            market=task.market.upper(),
            stance=stance,
            summary=summary,
            findings=[
                AgentFinding(
                    finding_id=f"news-finding:{task.task_id}",
                    statement=summary,
                    stance=stance,
                    evidence_ids=[item.evidence_id for item in evidence],
                    caveats=["Headline presence does not establish causality or price impact."],
                )
            ],
            evidence=evidence,
            confidence=0.8 if records else 0.0,
            limitations=[] if records else ["Provider returned no news records."],
            model_version="deterministic-news-v1",
        )


class MacroAgent(_EvidenceAgent):
    """Report source-backed macro observations without fabricating missing series."""

    agent_id = "macro"
    agent_name = "Macro Agent"

    def __init__(self, provider: MacroProvider) -> None:
        self.provider = provider

    async def analyze(self, task: ResearchTask) -> AgentAnalysis:
        if not task.market:
            raise ValueError("Macro Agent requires task.market")
        records = self.provider.fetch(task.market)
        evidence = [
            EvidenceItem(
                evidence_id=f"macro:{record.observation_id}",
                source=record.source,
                claim=(
                    f"{record.series}={record.value} {record.unit} "
                    f"for period {record.period}"
                ),
                observed_at=record.observed_at,
                available_at=record.available_at,
                data_ref=f"macro-series:{record.series}",
                methodology="Point-in-time macro observation with explicit release availability.",
            )
            for record in records
        ]
        stance = Stance.NEUTRAL if records else Stance.INSUFFICIENT_DATA
        summary = (
            f"Collected {len(records)} macro observation(s) relevant to {task.market.upper()}; "
            "no directional conclusion is inferred from series presence alone."
        )
        return AgentAnalysis(
            task_id=task.task_id,
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            phase=ResearchPhase.INTELLIGENCE,
            market=task.market.upper(),
            stance=stance,
            summary=summary,
            findings=[
                AgentFinding(
                    finding_id=f"macro-finding:{task.task_id}",
                    statement=summary,
                    stance=stance,
                    evidence_ids=[item.evidence_id for item in evidence],
                    caveats=[
                        "Cross-series interpretation requires units, release timing, "
                        "and context."
                    ],
                )
            ],
            evidence=evidence,
            confidence=0.8 if records else 0.0,
            limitations=[] if records else ["Provider returned no macro observations."],
            model_version="deterministic-macro-v1",
        )
