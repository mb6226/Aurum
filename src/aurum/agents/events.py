"""Deterministic, evidence-linked market event classification for Phase A."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import Field

from aurum.agents.context import NewsProvider, NewsRecord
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


class EventType(StrEnum):
    CENTRAL_BANK = "central_bank"
    INFLATION = "inflation"
    EMPLOYMENT = "employment"
    GEOPOLITICAL = "geopolitical"
    ENERGY_SUPPLY = "energy_supply"
    REGULATORY = "regulatory"
    CRYPTO_NETWORK = "crypto_network"
    CORPORATE_EARNINGS = "corporate_earnings"
    OTHER = "other"


class DetectedEvent(StrictModel):
    """A classified news event with explicit source and matched text."""

    event_id: str
    event_type: EventType
    headline: str
    source: str
    published_at: datetime
    retrieved_at: datetime
    matched_terms: list[str] = Field(default_factory=list)
    markets: list[str] = Field(default_factory=list)
    url: str | None = None


_EVENT_TERMS: dict[EventType, tuple[str, ...]] = {
    EventType.CENTRAL_BANK: (
        "central bank",
        "interest rate",
        "policy rate",
        "rate decision",
        "federal reserve",
        "ecb",
        "bank of england",
        "monetary policy",
    ),
    EventType.INFLATION: (
        "inflation",
        "consumer price",
        "producer price",
        "cpi",
        "pce",
        "ppi",
    ),
    EventType.EMPLOYMENT: (
        "employment",
        "payroll",
        "unemployment",
        "jobs report",
        "nonfarm",
    ),
    EventType.GEOPOLITICAL: (
        "sanction",
        "military",
        "conflict",
        "ceasefire",
        "geopolitical",
        "border clash",
        "trade restriction",
    ),
    EventType.ENERGY_SUPPLY: (
        "opec",
        "oil production",
        "crude inventory",
        "oil inventory",
        "supply disruption",
        "pipeline",
        "production cut",
    ),
    EventType.REGULATORY: (
        "regulation",
        "regulatory",
        "sec ",
        "lawsuit",
        "approval",
        "ban",
        "legislation",
        "court ruling",
    ),
    EventType.CRYPTO_NETWORK: (
        "bitcoin halving",
        "ethereum",
        "network upgrade",
        "protocol",
        "blockchain",
        "crypto exchange",
        "wallet exploit",
    ),
    EventType.CORPORATE_EARNINGS: (
        "earnings",
        "revenue",
        "quarterly results",
        "profit warning",
        "profit forecast",
        "financial guidance",
    ),
}


def classify_news_event(record: NewsRecord) -> DetectedEvent:
    """Classify by transparent keyword rules; never infer price direction."""
    text = f"{record.headline} {record.summary}".casefold()
    matches = {
        event_type: [term for term in terms if term in text]
        for event_type, terms in _EVENT_TERMS.items()
    }
    matched_types = [event_type for event_type, terms in matches.items() if terms]
    # The taxonomy order defines deterministic precedence when terms overlap.
    event_type = matched_types[0] if matched_types else EventType.OTHER
    matched_terms = matches[event_type] if matched_types else []
    return DetectedEvent(
        event_id=f"event:{record.item_id}",
        event_type=event_type,
        headline=record.headline,
        source=record.source,
        published_at=record.published_at,
        retrieved_at=record.retrieved_at,
        matched_terms=matched_terms,
        markets=record.markets,
        url=record.url,
    )


class EventDetectionAgent:
    """Identify potentially material events from sourced news records."""

    agent_id = "event_detection"
    agent_name = "Event Detection Agent"

    def __init__(self, provider: NewsProvider) -> None:
        self.provider = provider

    async def analyze(self, task: ResearchTask) -> AgentAnalysis:
        if not task.market:
            raise ValueError("Event Detection Agent requires task.market")
        records = self.provider.fetch(task.market)
        relevant = [
            record
            for record in records
            if not record.markets or task.market.upper() in {m.upper() for m in record.markets}
        ]
        events = [classify_news_event(record) for record in relevant]
        evidence = [
            EvidenceItem(
                evidence_id=event.event_id,
                source=event.source,
                claim=(
                    f"Potential {event.event_type.value} event: {event.headline}. "
                    f"Matched terms: {', '.join(event.matched_terms) or 'none'}."
                ),
                observed_at=event.published_at,
                available_at=event.retrieved_at,
                data_ref=event.url,
                methodology=(
                    "Deterministic keyword taxonomy; classification is a review cue, "
                    "not verified causality."
                ),
            )
            for event in events
        ]
        findings = [
            AgentFinding(
                finding_id=f"event-finding:{event.event_id}",
                statement=(
                    f"News item classified as {event.event_type.value}; "
                    "classification does not imply market direction or materiality."
                ),
                stance=Stance.NEUTRAL,
                evidence_ids=[event.event_id],
                caveats=[
                    "Keyword classification may miss context, negation, and ambiguous wording.",
                    "Human or specialist review is required before treating an event as material.",
                ],
            )
            for event in events
        ]
        summary = (
            f"Classified {len(events)} sourced news item(s) for {task.market.upper()}; "
            "no directional impact was inferred."
        )
        return AgentAnalysis(
            task_id=task.task_id,
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            phase=ResearchPhase.INTELLIGENCE,
            market=task.market.upper(),
            stance=Stance.NEUTRAL if events else Stance.INSUFFICIENT_DATA,
            summary=summary,
            findings=findings,
            evidence=evidence,
            confidence=0.55 if events else 0.0,
            limitations=["Deterministic keyword baseline; not an NLP event-understanding model."]
            if events
            else ["Provider returned no applicable news records."],
            model_version="event-keyword-taxonomy-v1",
        )

    async def review(self, task: ResearchTask, target: AgentAnalysis) -> PeerReview:
        known = {item.evidence_id for item in target.evidence}
        dangling = sorted(
            {ref for finding in target.findings for ref in finding.evidence_ids if ref not in known}
        )
        return PeerReview(
            task_id=task.task_id,
            reviewer_agent_id=self.agent_id,
            target_agent_id=target.agent_id,
            verdict=ReviewVerdict.REQUEST_EVIDENCE if dangling else ReviewVerdict.ACCEPT,
            rationale=(
                "Event findings cite evidence absent from the analysis."
                if dangling
                else "Event findings have resolvable source evidence."
            ),
            missing_evidence=dangling,
        )
