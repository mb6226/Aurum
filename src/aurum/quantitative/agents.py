"""Deterministic Phase B quantitative specialists built on point-in-time returns."""

from __future__ import annotations

from collections.abc import Iterable

import pandas as pd

from aurum.agents.contracts import (
    AgentAnalysis,
    AgentFinding,
    EvidenceItem,
    PeerReview,
    Rebuttal,
    ResearchPhase,
    ResearchTask,
    ReviewVerdict,
    Stance,
)
from aurum.agents.market import MarketDataProvider
from aurum.quantitative.research import (
    correlation_matrix,
    descriptive_statistics,
    detect_return_anomalies,
    prepare_point_in_time_returns,
    rolling_volatility,
)


class _QuantitativeAgent:
    """Shared PIT loading, evidence creation, and independent review behaviour."""

    agent_id: str
    agent_name: str

    def __init__(
        self,
        provider: MarketDataProvider,
        markets: Iterable[str] = ("DJ30", "EURUSD", "USDINDEX", "WTI", "XAUUSD", "BTCUSD"),
    ) -> None:
        self.provider = provider
        self.markets = tuple(dict.fromkeys(market.upper() for market in markets))
        if not self.markets:
            raise ValueError("At least one market must be configured")

    def _selected_markets(self, task: ResearchTask) -> tuple[str, ...]:
        return (task.market.upper(),) if task.market else self.markets

    def _load_returns(self, task: ResearchTask) -> pd.DataFrame:
        frames: list[pd.DataFrame] = []
        for market in self._selected_markets(task):
            frame = self.provider.load(market)
            frame.columns = [str(column).strip().lower() for column in frame.columns]
            aliases = {
                "date": "timestamp",
                "datetime": "timestamp",
                "timestamp_utc": "timestamp",
            }
            for source, target in aliases.items():
                if source in frame.columns and target not in frame.columns:
                    frame = frame.rename(columns={source: target})
                    break
            if "symbol" not in frame.columns:
                frame["symbol"] = market
            elif not frame["symbol"].astype(str).str.upper().eq(market).all():
                raise ValueError(f"Provider returned mixed symbols for requested market {market}")
            frames.append(frame)
        combined = pd.concat(frames, ignore_index=True)
        return prepare_point_in_time_returns(combined)

    def _evidence(
        self,
        task: ResearchTask,
        returns: pd.DataFrame,
        metric: str,
        claim: str,
        methodology: str,
        market: str | None = None,
    ) -> EvidenceItem:
        observed = pd.to_datetime(returns["timestamp"], utc=True).max()
        available = pd.to_datetime(returns["return_available_at"], utc=True).max()
        scope = market or "cross-market"
        return EvidenceItem(
            evidence_id=f"quant:{self.agent_id}:{scope}:{task.task_id}",
            source="point_in_time_market_dataset",
            claim=claim,
            observed_at=observed.to_pydatetime(),
            available_at=max(available.to_pydatetime(), observed.to_pydatetime()),
            data_ref=f"quantitative:{scope}:{metric}",
            methodology=methodology,
        )

    def _analysis(
        self,
        task: ResearchTask,
        summary: str,
        evidence: list[EvidenceItem],
        *,
        stance: Stance = Stance.NEUTRAL,
        confidence: float = 0.65,
        caveats: list[str] | None = None,
        limitations: list[str] | None = None,
    ) -> AgentAnalysis:
        finding = AgentFinding(
            finding_id=f"{self.agent_id}-finding:{task.task_id}",
            statement=summary,
            stance=stance,
            evidence_ids=[item.evidence_id for item in evidence],
            caveats=caveats or ["Quantitative outputs are descriptive research, not forecasts."],
        )
        return AgentAnalysis(
            task_id=task.task_id,
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            phase=ResearchPhase.QUANTITATIVE,
            market=task.market.upper() if task.market else None,
            stance=stance,
            summary=summary,
            findings=[finding],
            evidence=evidence,
            confidence=confidence,
            limitations=limitations or [],
            model_version="deterministic-quant-v1",
        )

    async def rebut(
        self,
        task: ResearchTask,
        review: PeerReview,
        target: AgentAnalysis,
    ) -> Rebuttal | None:
        """Return a bounded, auditable response without fabricating new evidence."""
        if review.target_agent_id != self.agent_id or target.agent_id != self.agent_id:
            return None
        if review.verdict == ReviewVerdict.ACCEPT:
            return None

        concerns = list(review.concerns)
        missing = list(review.missing_evidence)
        unresolved = concerns + [f"Missing evidence requested: {item}" for item in missing]
        if not unresolved:
            unresolved = [review.rationale]
        return Rebuttal(
            task_id=task.task_id,
            agent_id=self.agent_id,
            review_agent_id=review.reviewer_agent_id,
            response=(
                "The challenge is recorded. This deterministic specialist does not "
                "claim that its current calculation resolves the methodological concern; "
                "no unsupported counter-evidence has been added."
            ),
            accepted_concerns=concerns,
            unresolved_concerns=unresolved,
        )

    async def review(self, task: ResearchTask, target: AgentAnalysis) -> PeerReview:
        valid = {item.evidence_id for item in target.evidence}
        dangling = sorted(
            {ref for finding in target.findings for ref in finding.evidence_ids if ref not in valid}
        )
        material = " ".join(
            [
                target.summary,
                *target.limitations,
                *(item.methodology or "" for item in target.evidence),
                *(caveat for finding in target.findings for caveat in finding.caveats),
            ]
        ).lower()
        review_lenses = {
            "statistical_analysis": (
                "autocorrelation",
                "Check whether serial dependence and distributional assumptions are addressed.",
            ),
            "time_series": (
                "regular",
                "Check whether sampling regularity, gaps, and structural breaks are addressed.",
            ),
            "volatility": (
                "annualiz",
                "Check whether volatility scaling, window choice, and clustering "
                "limitations are explicit.",
            ),
            "correlation": (
                "rolling",
                "Check whether time-varying dependence and sample instability are acknowledged.",
            ),
            "anomaly_detection": (
                "source",
                "Check whether flagged observations are validated against source quality "
                "and event context.",
            ),
            "quant_research": (
                "out-of-sample",
                "Check whether predictive claims are separated from descriptive evidence "
                "and out-of-sample validation.",
            ),
        }
        token, concern = review_lenses[self.agent_id]
        concerns = [] if token in material else [concern]
        if dangling:
            verdict = ReviewVerdict.REQUEST_EVIDENCE
            rationale = "Quantitative finding contains unresolved evidence references."
        elif concerns:
            verdict = ReviewVerdict.CHALLENGE
            rationale = (
                f"{self.agent_name} raised a substantive methodological challenge "
                f"against {target.agent_name}."
            )
        else:
            verdict = ReviewVerdict.ACCEPT
            rationale = (
                f"{self.agent_name} found its review criteria addressed in "
                f"{target.agent_name}'s disclosed methodology and limitations."
            )
        return PeerReview(
            task_id=task.task_id,
            reviewer_agent_id=self.agent_id,
            target_agent_id=target.agent_id,
            verdict=verdict,
            rationale=rationale,
            concerns=concerns,
            missing_evidence=dangling,
        )


class StatisticalAnalysisAgent(_QuantitativeAgent):
    agent_id = "statistical_analysis"
    agent_name = "Statistical Analysis Agent"

    async def analyze(self, task: ResearchTask) -> AgentAnalysis:
        returns = self._load_returns(task)
        stats = descriptive_statistics(returns)
        evidence = []
        for row in stats.to_dict(orient="records"):
            symbol = row["symbol"]
            claim = (
                f"n={row['observations']}; mean={row['mean']}; std={row['std']}; "
                f"median={row['median']}; skew={row['skew']}; kurtosis={row['kurtosis']}"
            )
            subset = returns.loc[returns["symbol"] == symbol]
            evidence.append(
                self._evidence(
                    task,
                    subset,
                    "descriptive_statistics",
                    claim,
                    "Per-market sample moments computed from point-in-time one-period returns.",
                    symbol,
                )
            )
        summary = "Descriptive return statistics computed: " + "; ".join(
            f"{row['symbol']} n={row['observations']} mean={row['mean']:.6g} std={row['std']:.6g}"
            for row in stats.to_dict(orient="records")
        )
        return self._analysis(task, summary, evidence)


class TimeSeriesAgent(_QuantitativeAgent):
    agent_id = "time_series"
    agent_name = "Time Series Agent"

    async def analyze(self, task: ResearchTask) -> AgentAnalysis:
        returns = self._load_returns(task)
        evidence = []
        details = []
        for symbol, group in returns.groupby("symbol", sort=True):
            values = group["return_1"].dropna().astype(float)
            lag1 = float(values.autocorr(lag=1)) if len(values) > 2 else float("nan")
            evidence.append(
                self._evidence(
                    task,
                    group,
                    "lag1_autocorrelation",
                    f"observations={len(values)}; lag1_autocorrelation={lag1}",
                    "Sample lag-1 autocorrelation of ordered one-period returns; "
                    "no stationarity claim.",
                    str(symbol),
                )
            )
            details.append(f"{symbol} n={len(values)} lag1_autocorr={lag1:.5g}")
        return self._analysis(
            task,
            "Time-series dependence diagnostics: " + "; ".join(details),
            evidence,
            caveats=[
                "Lag-1 autocorrelation alone does not establish stationarity or predictability."
            ],
            limitations=[
                "ADF/KPSS stationarity tests and structural-break diagnostics are not implemented."
            ],
        )


class VolatilityAgent(_QuantitativeAgent):
    agent_id = "volatility"
    agent_name = "Volatility Agent"

    def __init__(
        self,
        provider: MarketDataProvider,
        markets=("DJ30", "EURUSD", "USDINDEX", "WTI", "XAUUSD", "BTCUSD"),
        window: int = 20,
    ) -> None:
        super().__init__(provider, markets)
        if window < 2:
            raise ValueError("Volatility window must be at least 2")
        self.window = window

    async def analyze(self, task: ResearchTask) -> AgentAnalysis:
        returns = self._load_returns(task)
        result = rolling_volatility(returns, self.window)
        evidence = []
        details = []
        for symbol, group in result.groupby("symbol", sort=True):
            latest = group["volatility"].dropna()
            value = float(latest.iloc[-1]) if not latest.empty else float("nan")
            evidence.append(
                self._evidence(
                    task,
                    group,
                    "rolling_volatility",
                    f"window={self.window}; latest_return_std={value}",
                    (
                        f"Trailing sample standard deviation over {self.window} "
                        "returns; no annualization."
                    ),
                    str(symbol),
                )
            )
            details.append(f"{symbol} volatility={value:.6g}")
        return self._analysis(
            task,
            "Trailing volatility estimates: " + "; ".join(details),
            evidence,
            caveats=["Volatility is a backward-looking dispersion estimate, not a loss bound."],
        )


class CorrelationAgent(_QuantitativeAgent):
    agent_id = "correlation"
    agent_name = "Correlation Agent"

    def __init__(
        self,
        provider: MarketDataProvider,
        markets=("DJ30", "EURUSD", "USDINDEX", "WTI", "XAUUSD", "BTCUSD"),
        minimum_overlap: int = 30,
    ) -> None:
        super().__init__(provider, markets)
        if minimum_overlap < 2:
            raise ValueError("minimum_overlap must be at least 2")
        self.minimum_overlap = minimum_overlap

    async def analyze(self, task: ResearchTask) -> AgentAnalysis:
        returns = self._load_returns(task)
        matrix = correlation_matrix(returns, self.minimum_overlap)
        evidence = []
        pairs = []
        for left_index, left in enumerate(matrix.columns):
            for right in matrix.columns[left_index + 1 :]:
                value = matrix.loc[left, right]
                pairs.append(
                    f"{left}/{right}={value:.5g}"
                    if pd.notna(value)
                    else f"{left}/{right}=insufficient"
                )
        evidence.append(
            self._evidence(
                task,
                returns,
                "aligned_return_correlations",
                f"minimum_overlap={self.minimum_overlap}; pairwise_correlations={pairs}",
                (
                    "Pearson correlation on exact timestamp-aligned returns "
                    "with minimum pairwise overlap."
                ),
            )
        )
        return self._analysis(
            task,
            "Cross-market return correlations: "
            + ("; ".join(pairs) if pairs else "no eligible market pairs"),
            evidence,
            caveats=[
                "Correlation is sample-dependent and does not imply causation "
                "or stable diversification."
            ],
        )


class AnomalyDetectionAgent(_QuantitativeAgent):
    agent_id = "anomaly_detection"
    agent_name = "Anomaly Detection Agent"

    def __init__(
        self,
        provider: MarketDataProvider,
        markets=("DJ30", "EURUSD", "USDINDEX", "WTI", "XAUUSD", "BTCUSD"),
        window: int = 60,
        threshold: float = 4.5,
    ) -> None:
        super().__init__(provider, markets)
        self.window = window
        self.threshold = threshold

    async def analyze(self, task: ResearchTask) -> AgentAnalysis:
        returns = self._load_returns(task)
        result = detect_return_anomalies(returns, self.window, self.threshold)
        evidence = []
        details = []
        for symbol, group in result.groupby("symbol", sort=True):
            flagged = group.loc[group["is_anomaly"]]
            latest_score = group["robust_z_score"].iloc[-1]
            evidence.append(
                self._evidence(
                    task,
                    group,
                    "robust_return_anomalies",
                    f"window={self.window}; threshold={self.threshold}; "
                    f"flagged_count={len(flagged)}; latest_score={latest_score}",
                    "Trailing median/MAD robust score; baseline excludes the current observation.",
                    str(symbol),
                )
            )
            details.append(f"{symbol} anomalies={len(flagged)} latest_score={latest_score:.5g}")
        return self._analysis(
            task,
            "Robust return anomaly screen: " + "; ".join(details),
            evidence,
            caveats=[
                "Flags are screening alerts; inspect source data and market "
                "events before interpretation."
            ],
        )


class QuantResearchAgent(_QuantitativeAgent):
    agent_id = "quant_research"
    agent_name = "Quant Research Agent"

    async def analyze(self, task: ResearchTask) -> AgentAnalysis:
        returns = self._load_returns(task)
        stats = descriptive_statistics(returns)
        vol = rolling_volatility(returns, 20)
        anomaly = detect_return_anomalies(returns, 60, 4.5)
        evidence = [
            self._evidence(
                task,
                returns,
                "research_overview",
                (
                    f"markets={stats['symbol'].tolist()}; "
                    f"observations={stats['observations'].to_dict()}; "
                    f"anomalies={int(anomaly['is_anomaly'].sum())}"
                ),
                "Research overview combining descriptive statistics, trailing volatility, "
                "and robust anomaly screening.",
            )
        ]
        latest_vol = vol.groupby("symbol")["volatility"].last().to_dict()
        summary = (
            f"Quantitative research overview for {len(stats)} market(s): "
            f"observations={stats.set_index('symbol')['observations'].to_dict()}; "
            f"latest_volatility={latest_vol}; anomaly_flags={int(anomaly['is_anomaly'].sum())}."
        )
        return self._analysis(
            task,
            summary,
            evidence,
            caveats=["This is exploratory descriptive research, not a validated predictive model."],
            limitations=[
                "No hypothesis significance testing, model fitting, or out-of-sample "
                "validation is performed."
            ],
        )
