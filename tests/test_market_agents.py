from datetime import UTC, datetime, timedelta

import pandas as pd
import pytest

from aurum.agents.contracts import ResearchPhase, ResearchTask, Stance
from aurum.agents.market import (
    DataQualityAgent,
    InMemoryMarketDataProvider,
    TechnicalAnalysisAgent,
)


def sample_market(rows: int = 80) -> pd.DataFrame:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    close = [100.0 + index * 0.2 for index in range(rows)]
    return pd.DataFrame(
        {
            "date": [start + timedelta(minutes=index) for index in range(rows)],
            "open": close,
            "high": [value + 0.5 for value in close],
            "low": [value - 0.5 for value in close],
            "close": close,
            "volume": [10.0] * rows,
        }
    )


@pytest.mark.asyncio
async def test_data_quality_agent_validates_market_candles() -> None:
    provider = InMemoryMarketDataProvider({"EURUSD": sample_market()})
    task = ResearchTask(\n        task_id="dq-1",\n        phase=ResearchPhase.INTELLIGENCE,\n        objective="Check data",\n        market="EURUSD",\n    )

    result = await DataQualityAgent(provider).analyze(task)

    assert result.agent_id == "data"
    assert result.stance == Stance.NEUTRAL
    assert result.evidence[0].data_ref == "market:EURUSD"
    assert result.limitations == []


@pytest.mark.asyncio
async def test_data_quality_agent_flags_invalid_ohlcv() -> None:
    frame = sample_market()
    frame.loc[10, "high"] = 1.0
    provider = InMemoryMarketDataProvider({"BTCUSD": frame})
    task = ResearchTask(\n        task_id="dq-2",\n        phase=ResearchPhase.INTELLIGENCE,\n        objective="Check data",\n        market="BTCUSD",\n    )

    result = await DataQualityAgent(provider).analyze(task)

    assert result.stance == Stance.MIXED
    assert any("OHLCV constraints" in issue for issue in result.limitations)


@pytest.mark.asyncio
async def test_technical_agent_calculates_indicators_and_evidence() -> None:
    provider = InMemoryMarketDataProvider({"XAUUSD": sample_market()})
    task = ResearchTask(\n        task_id="ta-1",\n        phase=ResearchPhase.INTELLIGENCE,\n        objective="Analyze trend",\n        market="XAUUSD",\n    )

    result = await TechnicalAnalysisAgent(provider).analyze(task)

    assert result.agent_id == "technical"
    assert result.stance == Stance.BULLISH
    assert "RSI14" in result.summary
    assert result.evidence[0].methodology
    assert result.evidence[0].available_at >= result.evidence[0].observed_at


@pytest.mark.asyncio
async def test_technical_agent_declines_short_history() -> None:
    provider = InMemoryMarketDataProvider({"WTI": sample_market(12)})
    task = ResearchTask(\n        task_id="ta-2",\n        phase=ResearchPhase.INTELLIGENCE,\n        objective="Analyze trend",\n        market="WTI",\n    )

    result = await TechnicalAnalysisAgent(provider).analyze(task)

    assert result.stance == Stance.INSUFFICIENT_DATA
    assert result.confidence == 0.0
