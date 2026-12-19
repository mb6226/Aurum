"""Registry of specialist roles planned in the Aurum roadmap."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class AgentRole:
    agent_id: str
    name: str
    phase: str
    responsibility: str
    may_review: tuple[str, ...] = ()


def _role(agent_id: str, name: str, phase: str, responsibility: str) -> AgentRole:
    return AgentRole(agent_id, name, phase, responsibility)


AGENT_CATALOG: tuple[AgentRole, ...] = (
    _role("data", "Data Agent", "phase_a", "Ingestion, normalization, quality, provenance."),
    _role("news", "News Agent", "phase_a", "News collection, deduplication, event extraction."),
    _role(
        "event_detection",
        "Event Detection Agent",
        "phase_a",
        "Classify sourced market events with transparent rules and evidence links.",
    ),
    _role("macro", "Macro Agent", "phase_a", "Macroeconomic data and cross-asset context."),
    _role(
        "technical",
        "Technical Agent",
        "phase_a",
        "Price structure and deterministic technical indicators.",
    ),
    _role(
        "fundamental",
        "Fundamental Agent",
        "phase_a",
        "Fundamental drivers and valuation evidence.",
    ),
    _role(
        "sentiment",
        "Sentiment Agent",
        "phase_a",
        "Market positioning and sentiment evidence.",
    ),
    _role(
        "market_regime",
        "Market Regime Agent",
        "phase_a",
        "Regime classification and transition evidence.",
    ),
    _role(
        "supervisor",
        "Supervisor Agent",
        "phase_a",
        "Task routing, escalation, and evidence-preserving synthesis.",
    ),
    _role(
        "quant_research",
        "Quant Research Agent",
        "phase_b",
        "Research hypotheses and quantitative methods.",
    ),
    _role(
        "statistical_analysis",
        "Statistical Analysis Agent",
        "phase_b",
        "Statistical tests, inference, and diagnostics.",
    ),
    _role(
        "time_series",
        "Time Series Agent",
        "phase_b",
        "Time-series structure, stationarity, and forecasting diagnostics.",
    ),
    _role(
        "volatility",
        "Volatility Agent",
        "phase_b",
        "Volatility estimation and risk dynamics.",
    ),
    _role(
        "correlation",
        "Correlation Agent",
        "phase_b",
        "Dependence, correlation, and diversification analysis.",
    ),
    _role(
        "anomaly_detection",
        "Anomaly Detection Agent",
        "phase_b",
        "Outlier and market anomaly research.",
    ),
    _role(
        "machine_learning",
        "Machine Learning Agent",
        "phase_b",
        "Feature engineering, training, and model diagnostics.",
    ),
    _role(
        "strategy_research",
        "Strategy Research Agent",
        "phase_b",
        "Trading-strategy hypotheses for research only.",
    ),
    _role(
        "backtesting",
        "Backtesting Agent",
        "phase_b",
        "Reproducible simulation with costs and execution assumptions.",
    ),
    _role(
        "model_validation",
        "Model Validation Agent",
        "phase_b",
        "Out-of-sample, walk-forward, and leakage checks.",
    ),
    _role(
        "chief_investment",
        "Chief Investment Agent",
        "phase_c",
        "Coordinate investment research and committee materials.",
    ),
    _role(
        "macro_strategist",
        "Macro Strategist",
        "phase_c",
        "Translate macro scenarios into market implications.",
    ),
    _role(
        "equity_research",
        "Equity Research Agent",
        "phase_c",
        "Equity issuer, sector, and valuation research.",
    ),
    _role(
        "crypto_research",
        "Crypto Research Agent",
        "phase_c",
        "Crypto network, market, and protocol research.",
    ),
    _role(
        "portfolio_analyst",
        "Portfolio Analyst",
        "phase_c",
        "Portfolio exposures, concentration, and scenario impact.",
    ),
    _role(
        "risk_manager",
        "Risk Manager",
        "phase_c",
        "Independent risk challenge and policy checks.",
    ),
    _role(
        "scenario_analyst",
        "Scenario Analyst",
        "phase_c",
        "Bull, base, bear, and stress scenario analysis.",
    ),
    _role(
        "investment_committee",
        "Investment Committee",
        "phase_c",
        "Review evidence, dissent, and decision-support conclusions.",
    ),
)

AGENT_BY_ID = {role.agent_id: role for role in AGENT_CATALOG}
