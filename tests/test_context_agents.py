from datetime import UTC, datetime

import pytest

from aurum.agents.context import (
    MacroAgent,
    MacroRecord,
    NewsAgent,
    NewsRecord,
)
from aurum.agents.contracts import ResearchPhase, ResearchTask, Stance


class StubNewsProvider:
    def __init__(self, records: list[NewsRecord]) -> None:
        self.records = records

    def fetch(self, market: str) -> list[NewsRecord]:
        assert market == "XAUUSD"
        return self.records


class StubMacroProvider:
    def __init__(self, records: list[MacroRecord]) -> None:
        self.records = records

    def fetch(self, market: str) -> list[MacroRecord]:
        assert market == "EURUSD"
        return self.records


def task(market: str) -> ResearchTask:
    return ResearchTask(
        task_id=f"context-{market.lower()}",
        phase=ResearchPhase.INTELLIGENCE,
        objective="Collect context evidence",
        market=market,
    )


@pytest.mark.asyncio
async def test_news_agent_preserves_source_and_publication_time() -> None:
    published = datetime(2026, 12, 19, 8, 0, tzinfo=UTC)
    retrieved = datetime(2026, 12, 19, 8, 3, tzinfo=UTC)
    record = NewsRecord(
        item_id="wire-001",
        source="Example Newswire",
        headline="Central bank publishes statement",
        summary="The statement was published.",
        published_at=published,
        retrieved_at=retrieved,
        url="https://example.test/story",
        markets=["XAUUSD"],
    )

    result = await NewsAgent(StubNewsProvider([record])).analyze(task("XAUUSD"))

    assert result.agent_id == "news"
    assert result.stance == Stance.NEUTRAL
    assert result.evidence[0].source == "Example Newswire"
    assert result.evidence[0].observed_at == published
    assert result.evidence[0].available_at == retrieved
    assert "not been inferred" in result.summary


@pytest.mark.asyncio
async def test_news_agent_reports_missing_data_without_guessing() -> None:
    result = await NewsAgent(StubNewsProvider([])).analyze(task("XAUUSD"))

    assert result.stance == Stance.INSUFFICIENT_DATA
    assert result.confidence == 0.0
    assert result.evidence == []


@pytest.mark.asyncio
async def test_macro_agent_preserves_point_in_time_observation() -> None:
    observed = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
    released = datetime(2026, 12, 19, 7, 0, tzinfo=UTC)
    record = MacroRecord(
        observation_id="cpi-us-2026-11",
        series="US CPI YoY",
        value=2.7,
        unit="percent",
        period="2026-11",
        source="Example Statistics Office",
        observed_at=observed,
        available_at=released,
        markets=["EURUSD"],
    )

    result = await MacroAgent(StubMacroProvider([record])).analyze(task("EURUSD"))

    assert result.agent_id == "macro"
    assert result.stance == Stance.NEUTRAL
    assert result.evidence[0].observed_at == observed
    assert result.evidence[0].available_at == released
    assert "2.7 percent" in result.evidence[0].claim


@pytest.mark.asyncio
async def test_macro_agent_marks_empty_provider_as_insufficient() -> None:
    result = await MacroAgent(StubMacroProvider([])).analyze(task("EURUSD"))

    assert result.stance == Stance.INSUFFICIENT_DATA
    assert result.limitations
