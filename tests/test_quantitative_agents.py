"""Tests for Phase B quantitative specialist agents."""

import numpy as np
import pandas as pd
import pytest

from aurum.agents.audit_store import AuditStore
from aurum.agents.contracts import ResearchPhase, ResearchTask, ReviewVerdict
from aurum.agents.market import InMemoryMarketDataProvider
from aurum.agents.runtime import ResearchRuntime
from aurum.quantitative.phase_b import build_phase_b_agents


def pit_market(seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    timestamps = pd.date_range("2025-01-01", periods=100, freq="min", tz="UTC")
    returns = rng.normal(0.0001, 0.001, size=len(timestamps))
    close = 100.0 * np.cumprod(1.0 + returns)
    return pd.DataFrame(
        {
            "date": timestamps,
            "available_at": timestamps + pd.Timedelta(minutes=1),
            "open": close,
            "high": close * 1.001,
            "low": close * 0.999,
            "close": close,
            "volume": np.full(len(close), 100.0),
        }
    )


@pytest.mark.asyncio
async def test_phase_b_factory_builds_six_independent_quant_agents() -> None:
    provider = InMemoryMarketDataProvider(
        {
            "DJ30": pit_market(1),
            "XAUUSD": pit_market(2),
        }
    )
    agents = build_phase_b_agents(provider, ("DJ30", "XAUUSD"))

    assert [agent.agent_id for agent in agents] == [
        "statistical_analysis",
        "time_series",
        "volatility",
        "correlation",
        "anomaly_detection",
        "quant_research",
    ]


@pytest.mark.asyncio
async def test_phase_b_agents_execute_peer_review_and_audit(tmp_path) -> None:
    provider = InMemoryMarketDataProvider(
        {
            "DJ30": pit_market(1),
            "XAUUSD": pit_market(2),
        }
    )
    agents = build_phase_b_agents(provider, ("DJ30", "XAUUSD"))
    runtime = ResearchRuntime(agents, AuditStore(tmp_path / "phase-b.sqlite"))
    task = ResearchTask(
        task_id="phase-b-cross-asset",
        phase=ResearchPhase.QUANTITATIVE,
        objective="Describe point-in-time cross-market return behaviour",
    )

    result = await runtime.run_detailed(task)

    assert len(result.analyses) == 6
    assert len(result.reviews) == 30
    assert {analysis.phase for analysis in result.analyses} == {ResearchPhase.QUANTITATIVE}
    assert all(analysis.evidence for analysis in result.analyses)
    assert result.report["task"]["task_id"] == task.task_id
    assert result.markdown_report
    assert all(review.reviewer_agent_id != review.target_agent_id for review in result.reviews)
    assert any(review.verdict == ReviewVerdict.CHALLENGE for review in result.reviews)
    assert any(review.concerns for review in result.reviews)
    assert result.rebuttals
    assert all(rebuttal.unresolved_concerns for rebuttal in result.rebuttals)
    assert all(
        any(
            review.reviewer_agent_id == rebuttal.review_agent_id
            and review.target_agent_id == rebuttal.agent_id
            for review in result.reviews
        )
        for rebuttal in result.rebuttals
    )


@pytest.mark.asyncio
async def test_quant_agents_refuse_market_data_without_availability_time() -> None:
    frame = pit_market(1).drop(columns=["available_at"])
    provider = InMemoryMarketDataProvider({"DJ30": frame})
    agent = build_phase_b_agents(provider, ("DJ30",))[0]
    task = ResearchTask(
        task_id="missing-pit-time",
        phase=ResearchPhase.QUANTITATIVE,
        objective="Reject data without point-in-time availability",
        market="DJ30",
    )

    with pytest.raises(ValueError, match="available_at"):
        await agent.analyze(task)
