"""Registry of all specialist roles planned in the Aurum roadmap."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class AgentRole:
    agent_id: str
    name: str
    phase: str
    responsibility: str
    may_review: tuple[str, ...] = ()


AGENT_CATALOG: tuple[AgentRole, ...] = (
    AgentRole("data", "Data Agent", "phase_a", "Ingestion, normalization, quality, provenance."),
    AgentRole("news", "News Agent", "phase_a", "News collection, deduplication, event extraction."),
    AgentRole("macro", "Macro Agent", "phase_a", "Macroeconomic data and cross-asset context."),
    AgentRole("technical", "Technical Agent", "phase_a", "Price structure and deterministic technical indicators."),
    AgentRole("fundamental", "Fundamental Agent", "phase_a", "Fundamental drivers and valuation evidence."),
    AgentRole("sentiment", "Sentiment Agent", "phase_a", "Market positioning and sentiment evidence."),
    AgentRole("market_regime", "Market Regime Agent", "phase_a", "Regime classification and transition evidence."),
    AgentRole("supervisor", "Supervisor Agent", "phase_a", "Task routing, escalation, and evidence-preserving synthesis."),
    AgentRole("quant_research", "Quant Research Agent", "phase_b", "Research hypotheses and quantitative methods."),
    AgentRole("statistical_analysis", "Statistical Analysis Agent", "phase_b", "Statistical tests, inference, and diagnostics."),
    AgentRole("time_series", "Time Series Agent", "phase_b", "Time-series structure, stationarity, and forecasting diagnostics."),
    AgentRole("volatility", "Volatility Agent", "phase_b", "Volatility estimation and risk dynamics."),
    AgentRole("correlation", "Correlation Agent", "phase_b", "Dependence, correlation, and diversification analysis."),
    AgentRole("anomaly_detection", "Anomaly Detection Agent", "phase_b", "Outlier and market anomaly research."),
    AgentRole("machine_learning", "Machine Learning Agent", "phase_b", "Feature engineering, training, and model diagnostics."),
    AgentRole("strategy_research", "Strategy Research Agent", "phase_b", "Trading-strategy hypotheses for research only."),
    AgentRole("backtesting", "Backtesting Agent", "phase_b", "Reproducible simulation with costs and execution assumptions."),
    AgentRole("model_validation", "Model Validation Agent", "phase_b", "Out-of-sample, walk-forward, and leakage checks."),
    AgentRole("chief_investment", "Chief Investment Agent", "phase_c", "Coordinate investment research and committee materials."),
    AgentRole("macro_strategist", "Macro Strategist", "phase_c", "Translate macro scenarios into market implications."),
    AgentRole("equity_research", "Equity Research Agent", "phase_c", "Equity issuer, sector, and valuation research."),
    AgentRole("crypto_research", "Crypto Research Agent", "phase_c", "Crypto network, market, and protocol research."),
    AgentRole("portfolio_analyst", "Portfolio Analyst", "phase_c", "Portfolio exposures, concentration, and scenario impact."),
    AgentRole("risk_manager", "Risk Manager", "phase_c", "Independent risk challenge and policy checks."),
    AgentRole("scenario_analyst", "Scenario Analyst", "phase_c", "Bull, base, bear, and stress scenario analysis."),
    AgentRole("investment_committee", "Investment Committee", "phase_c", "Review evidence, dissent, and decision-support conclusions."),
)

AGENT_BY_ID = {role.agent_id: role for role in AGENT_CATALOG}
