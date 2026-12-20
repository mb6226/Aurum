# Aurum Development Roadmap

## Foundation — Multi-Agent Collaboration

- [x] Define the complete Phase A/B/C specialist role catalog.
- [x] Add typed research, evidence, analysis, peer-review, rebuttal, and supervisor-decision contracts.
- [x] Add a deterministic consensus summary that preserves dissent and blocking reviews.
- [x] Add SQLite-backed persistent audit storage for tasks, analyses, reviews, debate rounds, and supervisor decisions.
- [x] Add a provider-independent asynchronous runtime for concurrent specialist analysis, cross-agent peer review, consensus, Supervisor escalation, and audit persistence.
- [ ] Add model/provider adapters and bounded LangGraph orchestration.

## Phase A — Financial Market Intelligence

**Goal:** produce reliable, source-aware market briefings.

- [ ] Define asset, quote, candle, news, and macro data contracts.
- [x] Add initial deterministic Data, Technical, News, Event Detection, Macro, Sentiment, Market Regime, and asset-aware Fundamental specialists with evidence-backed outputs.
- [x] Add source-file inventory and memory-bounded, per-market M1 ingestion with six independent Parquet partitions.
- [ ] Complete production market-data provider integration for all six M1 markets.
- [ ] Complete production-grade Data, News, Macro, Technical, Fundamental, Sentiment, and Market Regime specialists using the shared contracts.
- [x] Enable independent analysis, peer review, and Supervisor escalation for the eight initial Phase A specialists.
- [x] Build provider interfaces and an initial Parquet market-data adapter for the pipeline dataset.
- [x] Add UTC timestamp normalization and initial per-market OHLCV, duplicate-timestamp, and potential-gap integrity summaries.
- [x] Add a configurable IANA-timezone session calendar engine with weekly/overnight sessions, holidays, date overrides, bounded gap scans, and explicit unconfigured states.
- [x] Add per-market data quality reports covering timestamp integrity, OHLCV validity, session completeness/conformity, availability provenance, and weighted readiness with unknown-state coverage.
- [x] Add deterministic OHLCV snapshot reconciliation by symbol and UTC timestamp, with duplicate-key isolation, explicit field tolerances, and auditable exceptions.
- [x] Add an append-only SQLite market-bar revision ledger with first-known/latest-known as-of resolution and cancellation history.
- [x] Add an initial canonical instrument master with provider-scoped, effective-dated symbol mappings and ambiguity/overlap rejection.
- [x] Add a provider-neutral raw market-data contract and local MEGA archive adapter with per-market loading and provenance fields.
- [x] Add an auditable source-readiness assessment that keeps unknown controls visible and separates cross-source agreement from source truth.
- [ ] Add independent external-vendor adapters, verified quote-convention mapping, and vendor-native correction/revision reconciliation.
- [ ] Verify vendor-specific quote metadata, timestamp convention, trading sessions, exchange/broker calendars, and holiday schedules for all six markets before enabling production calendar rules.
- [x] Add deterministic, source-linked news event classification with matched-term evidence and market applicability filtering.
- [ ] Implement integrated market overview and event/news summaries.
- [ ] Add technical and macro analysis services.
- [ ] Generate daily and weekly research reports.
- [ ] Track source provenance and report generation metadata.

**Exit criteria:** repeatable reports with traceable sources, explicit data freshness, and tested calculations.

## Phase B — Quantitative Market Analyst

**Goal:** turn observations into testable quantitative research.

- [x] Define explicit availability provenance states for historical M1 bars; retain unknown/unverified rows as non-PIT and require documented source semantics for strict eligibility.
- [ ] Verify the MEGA/vendor M1 timestamp and availability conventions, then build strict point-in-time research datasets for all six markets.
- [x] Add six deterministic quantitative specialists with point-in-time evidence, cross-agent peer review, audit, Supervisor escalation, and research-report generation.
- [x] Add a validated experiment configuration and SQLite hypothesis registry with result persistence.
- [x] Implement deterministic descriptive statistics, timestamp-aligned correlation, and rolling volatility primitives.
- [x] Add robust trailing-window return anomaly detection using a baseline that excludes the current observation.
- [x] Require explicit observation-availability timestamps for initial point-in-time return calculations; reject look-ahead availability.
- [x] Add immutable content-addressed Parquet dataset snapshots with SHA-256 manifests and integrity checks.
- [ ] Complete point-in-time dataset snapshots once historical bar-availability semantics are established and verified.
- [x] Add an initial point-in-time regime-conditioned descriptive research summary for externally supplied labels.
- [ ] Add causal regime detection.
- [x] Add deterministic specialist-specific quantitative peer-review criteria with recorded challenges and concerns.
- [x] Add one bounded quantitative rebuttal pass with validated review linkage, persisted dissent, and Supervisor escalation for unresolved challenges.
- [x] Add point-in-time regime mean comparisons with HAC-robust omnibus and pairwise inference plus multiple-testing correction.
- [x] Add per-market mean-return hypothesis tests with configurable family-wise/FDR p-value correction.
- [x] Add Newey-West HAC standard errors for mean-return inference, with configurable lag bandwidth and multiple-testing correction.
- [x] Add initial per-market ADF and KPSS stationarity diagnostics with conservative joint interpretation.
- [ ] Build a backtesting engine with realistic costs and execution assumptions.
- [ ] Add walk-forward validation and benchmark comparisons.
- [ ] Track experiment results and model versions.

**Exit criteria:** hypotheses can be tested reproducibly without look-ahead bias or data leakage.

## Phase C — Autonomous Investment Research

**Goal:** synthesize intelligence and quantitative evidence into decision support.

- [ ] Build investment-thesis and scenario schemas.
- [ ] Enable Chief Investment Agent and Investment Committee workflows with independent Risk Manager review.
- [ ] Add specialist research agents with explicit tool permissions.
- [ ] Add portfolio exposure and risk analysis.
- [ ] Introduce an independent risk engine and policy constraints.
- [ ] Preserve supporting and contradicting evidence.
- [ ] Add human review and approval workflows.
- [ ] Evaluate research quality and calibration over time.

**Exit criteria:** transparent, auditable research recommendations with uncertainty, counterarguments, and independent risk checks.

## Non-goals for the initial releases

- Live order execution.
- Unsupervised autonomous allocation of real capital.
- Treating LLM confidence as a calibrated probability.
- Publishing recommendations without data provenance and risk context.
