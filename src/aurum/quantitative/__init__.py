"""Quantitative research engines, experiment primitives, and Phase B agents."""

from aurum.quantitative.agents import (
    AnomalyDetectionAgent,
    CorrelationAgent,
    QuantResearchAgent,
    StatisticalAnalysisAgent,
    TimeSeriesAgent,
    VolatilityAgent,
)
from aurum.quantitative.hypothesis import (
    mean_return_hac_tests,
    mean_return_hypothesis_tests,
)
from aurum.quantitative.phase_b import build_phase_b_agents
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
from aurum.quantitative.snapshots import create_dataset_snapshot

__all__ = [
    "AnomalyDetectionAgent",
    "CorrelationAgent",
    "ExperimentConfig",
    "HypothesisRegistry",
    "QuantResearchAgent",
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
    "mean_return_hypothesis_tests",
    "rolling_volatility",
    "regime_conditioned_statistics",
    "stationarity_diagnostics",
]
