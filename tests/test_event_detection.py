from datetime import UTC, datetime

import pytest

from aurum.agents.context import NewsRecord
from aurum.agents.contracts import ResearchPhase, ResearchTask, Stance
from aurum.agents.events import EventDetectionAgent, EventType, classify_news_event


class StubNewsProvider:
    def __init__(self, records: list[NewsRecord]) -> None:
        self.records = records

    def fetch(self, market: str) -> list[NewsRecord]:
        assert market == "XAUUSD"
        return self.records


def make_record(
    item_id: str = "wire-1",
    headline: str = "Central bank keeps interest rate unchanged",
    markets: list[str] | None = None,
    summary: str = "The monetary policy decision was announced.",
) -> NewsRecord:
    return NewsRecord(
        item_id=item_id,
        source="Example Newswire",
        headline=headline,
        summary=summary,
        published_at=datetime(2026, 12, 18, 12, 0, tzinfo=UTC),
        retrieved_at=datetime(2026, 12, 18, 12, 2, tzinfo=UTC),
        url="https://example.test/event",
        markets=markets or ["XAUUSD"],
    )


def make_task() -> ResearchTask:
    return ResearchTask(
        task_id="events-xauusd",
        phase=ResearchPhase.INTELLIGENCE,
        objective="Identify sourced market events",
        market="XAUUSD",
    )


def test_classifier_identifies_central_bank_event_with_matched_terms() -> None:
    event = classify_news_event(make_record())

    assert event.event_type == EventType.CENTRAL_BANK
    assert "central bank" in event.matched_terms
    assert event.source == "Example Newswire"


def test_classifier_keeps_unmatched_news_as_other() -> None:
    event = classify_news_event(
        make_record(
            headline="Company announces new office",
            summary="The company opened a new office.",
        )
    )

    assert event.event_type == EventType.OTHER
    assert event.matched_terms == []


@pytest.mark.asyncio
async def test_event_agent_returns_source_linked_events_without_directional_claims() -> None:
    records = [
        make_record(),
        make_record(item_id="irrelevant", markets=["BTCUSD"]),
    ]
    agent = EventDetectionAgent(StubNewsProvider(records))

    result = await agent.analyze(make_task())

    assert result.agent_id == "event_detection"
    assert result.stance == Stance.NEUTRAL
    assert len(result.evidence) == 1
    assert result.evidence[0].source == "Example Newswire"
    assert result.evidence[0].observed_at == records[0].published_at
    assert result.evidence[0].available_at == records[0].retrieved_at
    assert "no directional impact" in result.summary
    assert result.findings[0].evidence_ids == [result.evidence[0].evidence_id]


@pytest.mark.asyncio
async def test_event_agent_marks_empty_provider_as_insufficient_data() -> None:
    result = await EventDetectionAgent(StubNewsProvider([])).analyze(make_task())

    assert result.stance == Stance.INSUFFICIENT_DATA
    assert result.evidence == []
    assert result.confidence == 0.0


@pytest.mark.asyncio
async def test_event_agent_peer_review_checks_evidence_references() -> None:
    agent = EventDetectionAgent(StubNewsProvider([make_record()]))
    analysis = await agent.analyze(make_task())

    target = analysis.model_copy(update={"agent_id": "news", "agent_name": "News Agent"})
    review = await agent.review(make_task(), target)

    assert review.verdict.value == "accept"
    assert review.reviewer_agent_id == "event_detection"
    assert review.target_agent_id == "news"
