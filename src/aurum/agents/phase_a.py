"""Composition root for the seven initial Phase A market-intelligence specialists."""

from __future__ import annotations

from aurum.agents.context import MacroAgent, MacroProvider, NewsAgent, NewsProvider
from aurum.agents.fundamental import FundamentalAgent, FundamentalProvider, FundamentalRecord
from aurum.agents.market import DataQualityAgent, MarketDataProvider, TechnicalAnalysisAgent
from aurum.agents.market_state import (
    MarketRegimeAgent,
    SentimentAgent,
    SentimentProvider,
)
from aurum.agents.runtime import ResearchAgent


class _EmptyFundamentalProvider:
    def fetch(self, market: str) -> list[FundamentalRecord]:
        return []


def build_phase_a_agents(
    market_data: MarketDataProvider,
    news: NewsProvider,
    macro: MacroProvider,
    sentiment: SentimentProvider,
    fundamental: FundamentalProvider | None = None,
) -> list[ResearchAgent]:
    """Build seven independent Phase A specialists using injected read-only providers.

    Providers are deliberately injected: this composition layer does not hide API
    credentials, choose vendors, or silently substitute fabricated data.
    """
    return [
        DataQualityAgent(market_data),
        NewsAgent(news),
        MacroAgent(macro),
        TechnicalAnalysisAgent(market_data),
        SentimentAgent(sentiment),
        MarketRegimeAgent(market_data),
        FundamentalAgent(fundamental or _EmptyFundamentalProvider()),
    ]
