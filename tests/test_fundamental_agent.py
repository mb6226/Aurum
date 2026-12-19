from datetime import UTC, datetime

import pytest

from aurum.agents.contracts import ResearchPhase, ResearchTask, Stance
from aurum.agents.fundamental import (
    AssetClass,
    FundamentalAgent,
    FundamentalRecord,
    MARKET_ASSET_CLASSES,
)


class StubFundamentalProvider:
    def __init__(self, records: list[FundamentalRecord]) -> None:
        self.records = records

    def fetch(self, market: str) -> list[FundamentalRecord]:
        return self.records


def make_task(market: str) -> ResearchTask:
    return ResearchTask(
        task_id=f"fundamental-{market.lower()}",
        phase=ResearchPhase.INTELLIGENCE,
        objective="Collect asset-class-appropriate fundamental observations",
        market=market,
    )


@pytest.mark.asyncio
async def test_fundamental_agent_filters_observations_by_asset_class() -> None:
    observed = datetime(2026, 12, 18, tzinfo=UTC)
    available = datetime(2026, 12, 19, tzinfo=UTC)
    records = [
        FundamentalRecord(
            observation_id="wti-inventories",
            metric="crude_inventory_change",
            value=-2.1,
            unit="million_barrels",
            source="Example Energy Agency",
            observed_at=observed,
            available_at=available,
            asset_classes=[AssetClass.ENERGY],
            markets=["WTI"],
        ),
        FundamentalRecord(
            observation_id="equity-pe",
            metric="price_earnings",
            value=20.0,
            unit="multiple",
            source="Example Equity Feed",
            observed_at=observed,
            available_at=available,
            asset_classes=[AssetClass.EQUITY_INDEX],
            markets=["DJ30"],
        ),
    ]

    result = await FundamentalAgent(StubFundamentalProvider(records)).analyze(make_task("WTI"))

    assert result.agent_id == "fundamental"
    assert result.stance == Stance.NEUTRAL
    assert len(result.evidence) == 1
    assert result.evidence[0].evidence_id == "fundamental:wti-inventories"
    assert "energy_commodity" in result.summary


@pytest.mark.asyncio
async def test_fundamental_agent_reports_missing_provider_data() -> None:
    result = await FundamentalAgent(StubFundamentalProvider([])).analyze(make_task("BTCUSD"))

    assert result.stance == Stance.INSUFFICIENT_DATA
    assert result.evidence == []
    assert result.confidence == 0.0


def test_six_initial_markets_have_explicit_asset_class_mappings() -> None:
    assert set(MARKET_ASSET_CLASSES) == {
        "DJ30",
        "EURUSD",
        "USDINDEX",
        "WTI",
        "XAUUSD",
        "BTCUSD",
    }
    assert MARKET_ASSET_CLASSES["BTCUSD"] == AssetClass.CRYPTO
    assert MARKET_ASSET_CLASSES["EURUSD"] == AssetClass.FX


@pytest.mark.asyncio
async def test_fundamental_agent_rejects_unknown_market() -> None:
    with pytest.raises(ValueError, match="No asset-class mapping"):
        await FundamentalAgent(StubFundamentalProvider([])).analyze(make_task("UNKNOWN"))


def test_fundamental_record_requires_applicability_scope() -> None:
    with pytest.raises(ValueError, match="must declare asset_classes or markets"):
        FundamentalRecord(
            observation_id="unscoped",
            metric="price_earnings",
            value=20.0,
            unit="multiple",
            source="test",
            observed_at=datetime(2026, 12, 18, tzinfo=UTC),
            available_at=datetime(2026, 12, 19, tzinfo=UTC),
        )


def test_fundamental_record_rejects_lookahead_availability() -> None:
    with pytest.raises(ValueError, match="available_at cannot be earlier"):
        FundamentalRecord(
            observation_id="future",
            metric="inventory_change",
            value=-2.1,
            unit="million_barrels",
            source="test",
            observed_at=datetime(2026, 12, 19, tzinfo=UTC),
            available_at=datetime(2026, 12, 18, tzinfo=UTC),
            asset_classes=[AssetClass.ENERGY],
        )
