# Quantitative Research Foundations

Aurum's Phase B starts with deterministic quantitative primitives. These functions are computation-only: they do not call an LLM, infer investment direction, or execute trades.

## Historical bar availability policy

Aurum distinguishes observation time from knowledge/availability time. The historical M1 ingestion pipeline does not infer that a timestamped bar was available at its event timestamp or at an assumed one-minute delay. If the source provides no documented availability field, the pipeline writes `available_at = NaT`, `availability_basis = unknown`, and `pit_eligible = false`. If an availability field exists but its semantics have not been explicitly documented, the timestamp is retained as `source_field_unverified` and remains ineligible for strict point-in-time research.

To opt in a source field after verifying its vendor specification and meaning, configure `AURUM_SOURCE_AVAILABILITY_SEMANTICS` with a precise description of the source field (for example, the vendor publication timestamp and its convention). The field must be named `available_at`, parse as UTC, and must not precede the observation timestamp. This configuration is an operator attestation, not automatic vendor verification; retain the vendor specification with dataset lineage. The pipeline summary reports eligible and ineligible rows and a `strict_pit_ready` flag. No synthetic lag proxy is silently substituted.

`prepare_point_in_time_returns` rejects rows marked `pit_eligible = false`, as well as missing/invalid availability timestamps. Existing direct callers without a `pit_eligible` column remain responsible for supplying genuinely observed availability times. This policy deliberately leaves legacy MEGA M1 data non-PIT until its source semantics are verified.

## Point-in-time input contract

The `prepare_point_in_time_returns(frame)` function expects one row per market and observation timestamp, with:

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

- stationarity_diagnostics: complementary Augmented Dickey-Fuller (ADF) and KPSS tests per market. ADF uses a unit-root null; KPSS uses a level-stationarity null. The joint interpretation is conservative and may be inconclusive. The function enforces minimum sample size and rejects constant/non-finite series. Test outcomes are diagnostics, not proof of stationarity.

## Regime-conditioned research

`regime_conditioned_statistics` compares descriptive return distributions across externally supplied market-regime labels. Inputs must include each return's availability time and the regime label's own availability time. Labels that became available after the return are rejected to prevent look-ahead classification. The output reports observations, mean, sample standard deviation, median, 5th/95th percentiles, and observed timestamp range for each market/regime pair. Groups below the configured minimum are explicitly flagged. This first version is descriptive only: it does not infer regimes, test differences for statistical significance, or establish that a regime label was generated without future information. The regime provider must document its causal/point-in-time construction.

### Regime-conditioned inferential comparisons

`regime_mean_comparison_tests` compares per-market mean returns across externally supplied, point-in-time regime labels using an intercept-plus-regime-indicator OLS model with Newey-West HAC covariance. It returns an omnibus Wald chi-square test of equal regime means and HAC-robust pairwise mean contrasts. Omnibus p-values are corrected across markets; pairwise p-values are corrected across all tested pairs in the call. Minimum observations per regime, timestamp uniqueness, finite returns, and regime availability no later than return availability are enforced.

The HAC estimator operates on the ordered row sequence and assumes a single equally spaced time series. Sorting timestamps does not make irregular market-session data equally spaced; callers must construct a defensible regular observation sequence and choose the lag bandwidth. This test is inferential only: it does not establish causal regime effects, validate that regime labels were generated without future information, or adjust for regime-selection/data-snooping bias. Treat results as exploratory unless the regime model, sample, and comparison family were pre-specified.

## Multiple-testing-aware hypothesis tests

The mean-return hypothesis test performs one one-sample t-test per market against a configurable null mean. It reports sample size, estimated mean difference, t-statistic, raw p-value, adjusted p-value, and the decision at the configured alpha. The default Benjamini-Hochberg false-discovery-rate correction (fdr_bh) is applied across all market tests in the same call; Bonferroni, Holm, and Benjamini-Yekutieli (fdr_by) are also supported. The correction family is exactly the markets passed in one invocation, so researchers must include the complete pre-specified family rather than selectively testing markets. A significant mean is not evidence of persistence, predictability, or profitability; serial dependence, heteroskedasticity, structural breaks, and economic costs are not addressed by this simple test.

### HAC-robust mean-return inference

`mean_return_hac_tests` adds a Newey-West heteroskedasticity-and-autocorrelation-consistent (HAC) standard error to the per-market mean-return test. It supports the same one-sided/two-sided alternatives and family-wise/FDR correction options as the basic test. The default lag bandwidth follows the common `floor(4 * (n / 100) ** (2 / 9))` rule; researchers may set `max_lags` explicitly. Output includes the HAC standard error, test statistic, lag count, raw and adjusted p-values.

HAC inference is still asymptotic and depends on a defensible ordered, equally spaced observation sequence. The implementation uses row order (sorting by timestamp when supplied); it does not fill missing bars or repair irregular sampling. Researchers must construct a consistent observation frequency and choose a bandwidth appropriate to the dependence horizon. HAC does not solve structural breaks, nonstationarity, data snooping, or economic-cost questions. It is an improved mean-inference diagnostic, not proof of alpha or strategy profitability.

## Immutable dataset snapshots

The ingestion pipeline stores a content-addressed copy of each processed Parquet dataset under
`data/processed/snapshots/<sha256>/`. The snapshot ID is the SHA-256 digest of the exact
Parquet file bytes. Each snapshot contains the data file and a JSON manifest with the digest,
file size, row count, symbols, columns, and creation timestamp. Existing snapshots are verified
and returned unchanged; corrupted copies are rejected rather than overwritten.

These snapshots provide file-level reproducibility and provenance, but do **not** by themselves
make a dataset point-in-time safe. Historical M1 data still needs a defensible availability-time
rule or source publication metadata before it can be used in point-in-time quantitative research.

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
        stationarity_diagnostics,
    )

    returns = prepare_point_in_time_returns(point_in_time_prices)
    stats = descriptive_statistics(returns)
    correlations = correlation_matrix(returns, minimum_overlap=30)
    volatility = rolling_volatility(returns, window=60)
    anomalies = detect_return_anomalies(returns, window=120, threshold=4.5)
    stationarity = stationarity_diagnostics(returns, minimum_observations=50)
    mean_tests = mean_return_hypothesis_tests(returns, correction="fdr_bh")
    hac_mean_tests = mean_return_hac_tests(returns, correction="holm")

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

## Phase B specialist agents

The Phase B composition root is `build_phase_b_agents(provider, markets)`. It creates six independent specialists that can run through the shared `ResearchRuntime`:

- Statistical Analysis Agent: per-market return moments and descriptive distribution summaries.
- Time Series Agent: lag-1 return autocorrelation diagnostics.
- Volatility Agent: trailing return standard deviation.
- Correlation Agent: timestamp-aligned cross-market correlations.
- Anomaly Detection Agent: trailing robust median/MAD return screening.
- Quant Research Agent: evidence-linked overview of the descriptive research outputs.

Every specialist requires explicit, verified `available_at` values from the provider. Missing availability timestamps are rejected; they are never inferred from candle timestamps. The example below is runnable only when the Parquet dataset already contains valid `available_at` metadata. The current historical M1 ingestion pipeline must be extended with a documented bar-availability rule or source publication metadata before its output can be used as a point-in-time Quant dataset; do not fabricate this field. Findings cite evidence records with observation and availability times. Peer review now applies deterministic specialist-specific methodological checks: statistical assumptions and serial dependence, time-series sampling regularity, volatility scaling, correlation stability, anomaly source/event validation, and predictive versus descriptive claims. Reviewers record explicit challenges and concerns in the audit trail; unresolved disagreement remains visible to the Supervisor. These are transparent rule-based critiques, not independent recomputation or proof that a method is valid. The runtime also provides one bounded rebuttal pass: a challenged specialist can acknowledge concerns and explicitly retain unresolved items without inventing counter-evidence. Rebuttals are validated against their originating review and persisted in the debate-round audit record. Challenges, evidence requests, and blocks remain actionable for Supervisor escalation; a rebuttal does not silently clear an objection. This is a deterministic response protocol, not an LLM debate or independent recalculation. The runtime also provides consensus, Supervisor escalation, audit persistence, and report generation.

Example:

    from aurum.agents.audit_store import AuditStore
    from aurum.agents.contracts import ResearchPhase, ResearchTask
    from aurum.agents.market import ParquetMarketDataProvider
    from aurum.agents.runtime import ResearchRuntime
    from aurum.quantitative.phase_b import build_phase_b_agents

    provider = ParquetMarketDataProvider("data/processed/market_data.parquet")
    agents = build_phase_b_agents(provider)
    runtime = ResearchRuntime(agents, AuditStore("reports/phase_b_audit.sqlite"))
    task = ResearchTask(
        task_id="cross-asset-quant-001",
        phase=ResearchPhase.QUANTITATIVE,
        objective="Describe return distribution, volatility, correlation, and anomalies",
    )
    result = await runtime.run_detailed(task)
    print(result.markdown_report)

## Not implemented yet

This is an initial quantitative agent layer, not a complete Quant Research Platform. Causal regime detection, substantive statistical/model peer review, feature stores, model training, walk-forward validation, and backtesting with realistic costs remain future work. The initial ADF/KPSS diagnostics are not a full multiple-testing-aware statistical validation framework. No strategy should be considered validated based on these descriptive primitives alone.


## Market data quality and research readiness

The ingestion pipeline emits a per-market `quality_report` alongside the structural `data_integrity` summary. The report evaluates five separately visible dimensions:

- **Timestamp integrity:** invalid source timestamps (including rows rejected during normalization), duplicate timestamps, and out-of-order observations.
- **OHLCV validity:** non-finite/non-numeric values, impossible OHLC bounds, negative volume, and price-policy violations.
- **Session completeness:** observed in-session bars compared with missing M1 timestamps inside configured sessions. Closed-session minutes are excluded. Bounded scans are marked as truncated and cannot receive a clean-pass status.
- **Session conformity:** observed bars outside the configured instrument schedule.
- **Availability provenance:** proportion of observations explicitly eligible for strict point-in-time research.

The weighted research-readiness score uses timestamp integrity (25%), OHLCV validity (25%), session completeness (20%), session conformity (15%), and availability provenance (15%). Unknown dimensions are excluded from the weighted average, and `score_coverage_pct` reports how much of the configured weighting was actually evaluated. The report status is `blocked` for timestamp or OHLCV structural failures, `review` when a dimension is unknown or not fully ready, and `ready` only when all five dimensions pass and the score is at least 95. This score is a triage measure, not a guarantee of source accuracy or strategy validity.

Instrument conventions matter. Negative and zero prices are rejected by the default OHLCV policy, but `MarketDataQualityPolicy` supports explicit per-market exceptions. The pipeline accepts optional `AURUM_MARKET_QUALITY_POLICIES_JSON`, keyed by market symbol, for documented exceptions such as negative-price-capable futures. Do not enable an exception merely because it improves a score; verify the instrument and vendor contract first.

A missing session calendar leaves completeness and session-conformity dimensions as `unknown`, rather than treating an assumed 24/5 or 24/7 schedule as fact. Configure `AURUM_MARKET_SESSIONS_JSON` only after confirming the vendor's instrument hours, timezone, holidays, and bar timestamp convention. A calendar-aware scan only covers intervals between observed timestamps; first/last-history boundary coverage is not inferred.

Availability provenance is an independent research gate. Legacy MEGA M1 data remains non-PIT until source availability semantics are verified; a high structural quality score does not make it safe for point-in-time backtests.


## Source readiness assessment

Aurum exposes `assess_market_data_source` as a separate operational readiness
assessment. It requires a pinned provider/dataset identity, explicit instrument
mapping, quote-convention and availability-semantics attestations, and a market
data quality report. Unknown controls reduce score coverage and cannot be treated
as passes. The score is not a vendor-accuracy ranking or a probability. Cross-source
concordance is kept separate until canonical instrument identity and quote
conventions are verified. See `docs/SOURCE_READINESS.md`.
