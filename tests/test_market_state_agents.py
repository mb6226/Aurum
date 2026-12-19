from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pandas as pd
import pytest

from aurum.agents.contracts import ResearchPhase, ResearchTask, Stance
from aurum.agents.market import InMemoryMarketDataProvider
from aurum.agents.market_state import MarketRegimeAgent, SentimentAgent


@dataclass
class NewsText:
    item_id: str
    source: str
    text: str
    published_at: datetime
    retrieved_at: datetime


class InMemorySentimentProvider:
    def __init__(self, records: list[NewsText]) -> None:
        self.records = records

    def fetch(self, market: str) -> list[NewsText]:
        return self.records


def task(market: str = "EURUSD") -> ResearchTask:
    return ResearchTask(
        task_id="market-state-1",
        phase=ResearchPhase.INTELLIGENCE,
        objective="Assess sentiment and market regime",
        market=market,
    )


def trending_market(rows: int = 80) -> pd.DataFrame:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    close = [100.0 + index * 0.25 for index in range(rows)]
    return pd.DataFrame(
        {
            "date": [start + timedelta(minutes=index) for index in range(rows)],
            "open": close,
            "high": [value + 0.3 for value in close],
            "low": [value - 0.3 for value in close],
            "close": close,
            "volume": [100.0] * rows,
        }
    )


@pytest.mark.asyncio
async def test_sentiment_agent_scores_source_attributed_text() -> None:
    now = datetime.now(UTC)
    provider = InMemorySentimentProvider(
        [
            NewsText("n1", "wire-a", "Strong growth and bullish outlook", now, now),
            NewsText("n2", "wire-b", "Market rally remains resilient", now, now),
        ]
    )

    result = await SentimentAgent(provider).analyze(task())

    assert result.agent_id == "sentiment"
    assert result.stance == Stance.BULLISH
    assert len(result.evidence) == 2
    assert all(item.source.startswith("wire-") for item in result.evidence)
    assert "lexicon" in (result.model_version or "")


@pytest.mark.asyncio
async def test_sentiment_agent_reports_insufficient_data() -> None:
    result = await SentimentAgent(InMemorySentimentProvider([])).analyze(task())

    assert result.stance == Stance.INSUFFICIENT_DATA
    assert result.confidence == 0.0


@pytest.mark.asyncio
async def test_market_regime_agent_detects_trending_market() -> None:
    provider = InMemoryMarketDataProvider({"EURUSD": trending_market()})

    result = await MarketRegimeAgent(provider).analyze(task())

    assert result.agent_id == "market_regime"
    assert result.stance == Stance.BULLISH
    assert "trending_up" in result.summary
    assert result.evidence[0].methodology
