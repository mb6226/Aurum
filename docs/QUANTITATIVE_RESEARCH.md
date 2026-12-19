# Quantitative Research Foundations

Aurum's Phase B starts with deterministic quantitative primitives. These functions are computation-only: they do not call an LLM, infer investment direction, or execute trades.

## Point-in-time input contract

The prepare_point_in_time_returns(frame) function expects one row per market and observation timestamp, with:

| Column | Meaning |
|---|---|
| timestamp (or date) | Time represented by the observation, timezone-aware or parseable as UTC |
| available_at | Time the observation became available to the research process |
| symbol | Market identifier |
| close | Positive closing price |

The function rejects missing or invalid required values, duplicate market/timestamp pairs, non-positive prices, and observations whose availability precedes their timestamp. It does not infer available_at from a candle timestamp. One-period returns carry the later availability time of the two prices used to calculate them. Experiment timestamps must be timezone-aware. For revised observations, pass an explicit as_of cutoff: records unavailable by that instant are excluded and the latest available revision per market/timestamp is selected. Without as_of, duplicate market/timestamp rows remain an error.

## Initial analytical functions

- descriptive_statistics: per-market count, mean, standard deviation, median, skew, kurtosis, minimum, and maximum.
- correlation_matrix: pairwise return correlation after exact timestamp alignment, with a configurable minimum overlap.
- rolling_volatility: trailing sample standard deviation of returns. No annualization factor is assumed because market calendars and session conventions differ.
- detect_return_anomalies: robust rolling median/MAD score. The current observation is excluded from its own baseline to avoid contaminating the comparison window.

These are descriptive research features, not forecasts or trading signals. The anomaly detector is a screening cue and requires contextual review.

## Reproducible experiments

ExperimentConfig records the hypothesis, market universe, sample window, chronological train/test boundary, lookback, minimum observations, data snapshot ID, and code version. The validator requires:

    start_at < train_end < test_start <= end_at

HypothesisRegistry persists experiment specifications and result JSON in SQLite. An experiment ID cannot be reused with different configuration settings. Store immutable dataset snapshot identifiers and source-data hashes with each experiment result.

## Example

    from aurum.quantitative.research import (
        ExperimentConfig,
        HypothesisRegistry,
        prepare_point_in_time_returns,
        descriptive_statistics,
        correlation_matrix,
        rolling_volatility,
        detect_return_anomalies,
    )

    returns = prepare_point_in_time_returns(point_in_time_prices)
    stats = descriptive_statistics(returns)
    correlations = correlation_matrix(returns, minimum_overlap=30)
    volatility = rolling_volatility(returns, window=60)
    anomalies = detect_return_anomalies(returns, window=120, threshold=4.5)

    config = ExperimentConfig(
        experiment_id="cross-asset-volatility-001",
        hypothesis="Cross-asset return dependence changes across market conditions",
        markets=["DJ30", "EURUSD", "USDINDEX", "WTI", "XAUUSD", "BTCUSD"],
        start_at="2024-01-01T00:00:00Z",
        train_end="2025-06-30T23:59:00Z",
        test_start="2025-07-01T00:00:00Z",
        end_at="2026-01-01T00:00:00Z",
        data_snapshot_id="replace-with-data-snapshot-hash",
        code_version="replace-with-git-commit",
    )
    registry = HypothesisRegistry("reports/hypotheses.sqlite")
    registry.register(config)
    registry.record_result(
        config.experiment_id,
        {"statistics_rows": len(stats), "correlation_markets": list(correlations.columns)},
    )

## Not implemented yet

This foundation is not a complete Quant Research Platform. Statistical significance testing, stationarity diagnostics, dedicated quantitative agents, regime-conditioned research, feature stores, model training, walk-forward validation, and backtesting with realistic costs remain future work. No strategy should be considered validated based on these descriptive primitives alone.
