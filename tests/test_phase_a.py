from dataclasses import dataclass
from datetime import UTC, datetime

import pandas as pd
import pytest

from aurum.agents.audit_store import AuditStore
from aurum.agents.context import MacroRecord, NewsRecord
from aurum.agents.contracts import ResearchPhase, ResearchTask
from aurum.agents.market import InMemoryMarketDataProvider
from aurum.agents.phase_a import build_phase_a_agents
from aurum.agents.runtime import ResearchRuntime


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


def test_phase_a_factory_registers_all_eight_specialists() -> None:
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
        "event_detection",
        "macro",
        "technical",
        "sentiment",
        "market_regime",
        "fundamental",
    ]


@pytest.mark.asyncio
async def test_all_phase_a_agents_execute_peer_review_and_audit(tmp_path) -> None:
    dates = pd.date_range("2026-01-01", periods=80, freq="min", tz="UTC")
    close = pd.Series(range(100, 180), dtype=float)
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
    task = ResearchTask(
        task_id="phase-a-runtime-1",
        phase=ResearchPhase.INTELLIGENCE,
        objective="Run the Phase A specialists and cross-review their evidence.",
        market="DJ30",
    )
    store = AuditStore(tmp_path / "phase-a-audit.sqlite")

    decision = await ResearchRuntime(agents, store).run(task)
    artifacts = store.list_artifacts(task.task_id)

    assert decision.task_id == task.task_id
    assert len(artifacts["analyses"]) == 8
    assert len(artifacts["reviews"]) == 56
    assert len(artifacts["debate_rounds"]) == 1
    assert len(artifacts["supervisor_decisions"]) == 1
    assert {item["agent_id"] for item in artifacts["analyses"]} == {
        "data",
        "news",
        "event_detection",
        "macro",
        "technical",
        "sentiment",
        "market_regime",
        "fundamental",
    }
    assert all(
        review["reviewer_agent_id"] != review["target_agent_id"] for review in artifacts["reviews"]
    )
