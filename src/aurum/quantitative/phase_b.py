"""Composition root for Aurum Phase B quantitative specialists."""

from __future__ import annotations

from aurum.agents.market import MarketDataProvider
from aurum.agents.runtime import ResearchAgent
from aurum.quantitative.agents import (
    AnomalyDetectionAgent,
    CorrelationAgent,
    QuantResearchAgent,
    StatisticalAnalysisAgent,
    TimeSeriesAgent,
    VolatilityAgent,
)


def build_phase_b_agents(
    market_data: MarketDataProvider,
    markets: tuple[str, ...] = ("DJ30", "EURUSD", "USDINDEX", "WTI", "XAUUSD", "BTCUSD"),
) -> list[ResearchAgent]:
    """Build independent quantitative specialists over a shared read-only PIT provider."""
    return [
        StatisticalAnalysisAgent(market_data, markets),
        TimeSeriesAgent(market_data, markets),
        VolatilityAgent(market_data, markets),
        CorrelationAgent(market_data, markets),
        AnomalyDetectionAgent(market_data, markets),
        QuantResearchAgent(market_data, markets),
    ]
