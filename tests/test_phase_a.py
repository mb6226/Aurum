from dataclasses import dataclass
from datetime import UTC, datetime

import pandas as pd

from aurum.agents.context import MacroRecord, NewsRecord
from aurum.agents.market import InMemoryMarketDataProvider
from aurum.agents.phase_a import build_phase_a_agents


@dataclass
class _NewsProvider:
    def fetch(self, market: str) -> list[NewsRecord]:
        return [
            NewsRecord(
                item_id="news-1",
                source="test-wire",
                headline="Market update",
                summary="A sourced test headline.",
                published_at=datetime(2026, 1, 1, tzinfo=UTC),
                retrieved_at=datetime(2026, 1, 1, 0, 1, tzinfo=UTC),
                markets=[market],
            )
        ]


@dataclass
class _MacroProvider:
    def fetch(self, market: str) -> list[MacroRecord]:
        return [
            MacroRecord(
                observation_id="macro-1",
                series="policy_rate",
                value=4.0,
                unit="percent",
                period="2026-01",
                source="test-central-bank",
                observed_at=datetime(2026, 1, 1, tzinfo=UTC),
                available_at=datetime(2026, 1, 1, 0, 1, tzinfo=UTC),
                markets=[market],
            )
        ]


@dataclass
class _SentimentRecord:
    item_id: str = "sentiment-1"
    source: str = "test-feed"
    text: str = "Strong growth and resilient demand"
    published_at: datetime = datetime(2026, 1, 1, tzinfo=UTC)
    retrieved_at: datetime = datetime(2026, 1, 1, 0, 1, tzinfo=UTC)


@dataclass
class _SentimentProvider:
    def fetch(self, market: str) -> list[_SentimentRecord]:
        return [_SentimentRecord()]


def test_phase_a_factory_registers_all_six_specialists() -> None:
    dates = pd.date_range("2026-01-01", periods=60, freq="min", tz="UTC")
    close = pd.Series(range(100, 160), dtype=float)
    candles = pd.DataFrame(
        {
            "date": dates,
            "open": close - 0.2,
            "high": close + 0.5,
            "low": close - 0.5,
            "close": close,
            "volume": 10.0,
        }
    )
    agents = build_phase_a_agents(
        InMemoryMarketDataProvider({"DJ30": candles}),
        _NewsProvider(),
        _MacroProvider(),
        _SentimentProvider(),
    )

    assert [agent.agent_id for agent in agents] == [
        "data",
        "news",
        "macro",
        "technical",
        "sentiment",
        "market_regime",
    ]
