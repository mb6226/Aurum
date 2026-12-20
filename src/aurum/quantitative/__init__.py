"""Quantitative research engines, experiment primitives, and Phase B agents."""

from aurum.quantitative.agents import (
    AnomalyDetectionAgent,
    CorrelationAgent,
    QuantResearchAgent,
    StatisticalAnalysisAgent,
    TimeSeriesAgent,
    VolatilityAgent,
)
from aurum.quantitative.availability import (
    annotate_point_in_time_availability,
    availability_quality_summary,
)
from aurum.quantitative.hypothesis import (
    mean_return_hac_tests,
    mean_return_hypothesis_tests,
)
from aurum.quantitative.phase_b import build_phase_b_agents
from aurum.quantitative.quality import MarketDataQualityPolicy, market_data_quality_report
from aurum.quantitative.reconciliation import reconcile_market_data
from aurum.quantitative.regime_inference import regime_mean_comparison_tests
from aurum.quantitative.research import (
    ExperimentConfig,
    HypothesisRegistry,
    correlation_matrix,
    descriptive_statistics,
    detect_return_anomalies,
    prepare_point_in_time_returns,
    regime_conditioned_statistics,
    rolling_volatility,
    stationarity_diagnostics,
)
from aurum.quantitative.revisions import MarketBarRevision, MarketDataRevisionStore
from aurum.quantitative.sessions import MarketSessionCalendar, SessionWindow, session_gap_summary
from aurum.quantitative.source_assessment import assess_market_data_source
from aurum.quantitative.snapshots import create_dataset_snapshot

__all__ = [
    "AnomalyDetectionAgent",
    "annotate_point_in_time_availability",
    "availability_quality_summary",
    "assess_market_data_source",
    "CorrelationAgent",
    "ExperimentConfig",
    "HypothesisRegistry",
    "MarketBarRevision",
    "MarketDataQualityPolicy",
    "MarketDataRevisionStore",
    "MarketSessionCalendar",
    "QuantResearchAgent",
    "SessionWindow",
    "StatisticalAnalysisAgent",
    "TimeSeriesAgent",
    "VolatilityAgent",
    "build_phase_b_agents",
    "create_dataset_snapshot",
    "correlation_matrix",
    "descriptive_statistics",
    "detect_return_anomalies",
    "prepare_point_in_time_returns",
    "mean_return_hac_tests",
    "market_data_quality_report",
    "mean_return_hypothesis_tests",
    "rolling_volatility",
    "regime_conditioned_statistics",
    "regime_mean_comparison_tests",
    "reconcile_market_data",
    "stationarity_diagnostics",
    "session_gap_summary",
]
