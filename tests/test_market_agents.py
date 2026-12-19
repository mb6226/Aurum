from datetime import UTC, datetime, timedelta

import pandas as pd
import pytest

from aurum.agents.contracts import ResearchPhase, ResearchTask, Stance
from aurum.agents.market import (
    DataQualityAgent,
    InMemoryMarketDataProvider,
    ParquetMarketDataProvider,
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
    task = ResearchTask(
        task_id="dq-1",
        phase=ResearchPhase.INTELLIGENCE,
        objective="Check data",
        market="EURUSD",
    )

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
    task = ResearchTask(
        task_id="dq-2",
        phase=ResearchPhase.INTELLIGENCE,
        objective="Check data",
        market="BTCUSD",
    )

    result = await DataQualityAgent(provider).analyze(task)

    assert result.stance == Stance.MIXED
    assert any("OHLCV constraints" in issue for issue in result.limitations)


@pytest.mark.asyncio
async def test_technical_agent_calculates_indicators_and_evidence() -> None:
    provider = InMemoryMarketDataProvider({"XAUUSD": sample_market()})
    task = ResearchTask(
        task_id="ta-1",
        phase=ResearchPhase.INTELLIGENCE,
        objective="Analyze trend",
        market="XAUUSD",
    )

    result = await TechnicalAnalysisAgent(provider).analyze(task)

    assert result.agent_id == "technical"
    assert result.stance == Stance.BULLISH
    assert "RSI14" in result.summary
    assert result.evidence[0].methodology
    assert result.evidence[0].available_at >= result.evidence[0].observed_at


@pytest.mark.asyncio
async def test_technical_agent_declines_short_history() -> None:
    provider = InMemoryMarketDataProvider({"WTI": sample_market(12)})
    task = ResearchTask(
        task_id="ta-2",
        phase=ResearchPhase.INTELLIGENCE,
        objective="Analyze trend",
        market="WTI",
    )

    result = await TechnicalAnalysisAgent(provider).analyze(task)

    assert result.stance == Stance.INSUFFICIENT_DATA
    assert result.confidence == 0.0


def test_parquet_provider_loads_only_requested_market(tmp_path) -> None:
    eurusd = sample_market(30).assign(symbol="EURUSD")
    btcusd = sample_market(45).assign(symbol="BTCUSD")
    dataset = pd.concat([eurusd, btcusd], ignore_index=True)
    path = tmp_path / "market_data.parquet"
    dataset.to_parquet(path, index=False)

    loaded = ParquetMarketDataProvider(path).load("btcusd")

    assert len(loaded) == 45
    assert set(loaded["symbol"]) == {"BTCUSD"}
    assert loaded["date"].is_monotonic_increasing
    assert {"open", "high", "low", "close", "volume"}.issubset(loaded.columns)


def test_parquet_provider_fails_for_unavailable_market(tmp_path) -> None:
    path = tmp_path / "market_data.parquet"
    sample_market(20).assign(symbol="DJ30").to_parquet(path, index=False)

    with pytest.raises(ValueError, match="No candles found for XAUUSD"):
        ParquetMarketDataProvider(path).load("XAUUSD")



def test_parquet_provider_loads_market_partition_from_directory(tmp_path) -> None:
    dataset_dir = tmp_path / "markets"
    dataset_dir.mkdir()
    sample_market(30).assign(symbol="EURUSD").to_parquet(
        dataset_dir / "eurusd.parquet", index=False
    )
    sample_market(45).assign(symbol="BTCUSD").to_parquet(
        dataset_dir / "btcusd.parquet", index=False
    )

    provider = ParquetMarketDataProvider(dataset_dir)

    assert len(provider.load("EURUSD")) == 30
    assert len(provider.load("BTCUSD")) == 45
    assert set(provider.load("BTCUSD")["symbol"]) == {"BTCUSD"}
