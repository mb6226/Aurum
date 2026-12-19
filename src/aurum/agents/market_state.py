"""Deterministic sentiment and market-regime specialists for Phase A."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Protocol

import pandas as pd

from aurum.agents.contracts import (
    AgentAnalysis,
    AgentFinding,
    EvidenceItem,
    PeerReview,
    ResearchPhase,
    ResearchTask,
    ReviewVerdict,
    Stance,
)
from aurum.agents.market import MarketDataProvider

_POSITIVE = {
    "beat",
    "growth",
    "strong",
    "surge",
    "rally",
    "upgrade",
    "optimism",
    "bullish",
    "inflow",
    "resilient",
    "record",
}
_NEGATIVE = {
    "miss",
    "decline",
    "weak",
    "drop",
    "selloff",
    "downgrade",
    "fear",
    "bearish",
    "outflow",
    "crisis",
    "default",
}


class SentimentRecord(Protocol):
    """Minimal interface required from a source-attributed text provider."""

    item_id: str
    source: str
    text: str
    published_at: datetime
    retrieved_at: datetime


class SentimentProvider(Protocol):
    def fetch(self, market: str) -> list[SentimentRecord]: ...


class _EvidenceReviewAgent:
    """Shared independent review of finding-to-evidence references."""

    agent_id: str

    async def review(self, task: ResearchTask, target: AgentAnalysis) -> PeerReview:
        known = {item.evidence_id for item in target.evidence}
        dangling = sorted(
            {
                ref
                for finding in target.findings
                for ref in finding.evidence_ids
                if ref not in known
            }
        )
        return PeerReview(
            task_id=task.task_id,
            reviewer_agent_id=self.agent_id,
            target_agent_id=target.agent_id,
            verdict=ReviewVerdict.REQUEST_EVIDENCE if dangling else ReviewVerdict.ACCEPT,
            rationale=(
                "Finding references are not backed by evidence in the analysis."
                if dangling
                else "All finding evidence references resolve within the analysis."
            ),
            missing_evidence=dangling,
        )


class SentimentAgent(_EvidenceReviewAgent):
    """Transparent lexicon baseline; it does not claim human-level sentiment."""

    agent_id = "sentiment"
    agent_name = "Sentiment Agent"

    def __init__(self, provider: SentimentProvider) -> None:
        self.provider = provider

    async def analyze(self, task: ResearchTask) -> AgentAnalysis:
        if not task.market:
            raise ValueError("Sentiment Agent requires task.market")
        records = self.provider.fetch(task.market)
        scored: list[tuple[SentimentRecord, int]] = []
        for record in records:
            words = {word.strip(".,:;!?()[]{}\"'").lower() for word in record.text.split()}
            score = len(words & _POSITIVE) - len(words & _NEGATIVE)
            scored.append((record, score))

        total = sum(score for _, score in scored)
        if not scored:
            stance = Stance.INSUFFICIENT_DATA
        elif total > 0:
            stance = Stance.BULLISH
        elif total < 0:
            stance = Stance.BEARISH
        else:
            stance = Stance.NEUTRAL

        evidence = [
            EvidenceItem(
                evidence_id=f"sentiment:{record.item_id}",
                source=record.source,
                claim=f"Lexicon score {score} from supplied text: {record.text[:240]}",
                observed_at=record.published_at,
                available_at=record.retrieved_at,
                methodology="Transparent positive/negative keyword count; not a trained NLP model.",
            )
            for record, score in scored
        ]
        summary = (
            f"Lexicon sentiment for {task.market.upper()}: {stance.value}; "
            f"{len(records)} item(s), aggregate score {total}."
        )
        return AgentAnalysis(
            task_id=task.task_id,
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            phase=ResearchPhase.INTELLIGENCE,
            market=task.market.upper(),
            stance=stance,
            summary=summary,
            findings=[
                AgentFinding(
                    finding_id=f"sentiment-finding:{task.task_id}",
                    statement=summary,
                    stance=stance,
                    evidence_ids=[item.evidence_id for item in evidence],
                    caveats=[
                        "Lexicon scoring misses context, sarcasm, negation, "
                        "and domain-specific meaning."
                    ],
                )
            ],
            evidence=evidence,
            confidence=min(0.55, 0.2 + 0.05 * len(records)) if records else 0.0,
            limitations=[] if records else ["Provider returned no sentiment records."],
            model_version="lexicon-baseline-v1",
        )


class MarketRegimeAgent(_EvidenceReviewAgent):
    """Classify trend/range and relative volatility from trailing OHLCV history."""

    agent_id = "market_regime"
    agent_name = "Market Regime Agent"

    def __init__(self, provider: MarketDataProvider) -> None:
        self.provider = provider

    async def analyze(self, task: ResearchTask) -> AgentAnalysis:
        if not task.market:
            raise ValueError("Market Regime Agent requires task.market")
        frame = self.provider.load(task.market)
        frame.columns = [str(column).strip().lower() for column in frame.columns]
        required = {"close", "high", "low"}
        if not required.issubset(frame.columns) or not ({"date", "timestamp"} & set(frame.columns)):
            raise ValueError("Market Regime Agent requires timestamp and high/low/close")
        date_col = "date" if "date" in frame.columns else "timestamp"
        frame[date_col] = pd.to_datetime(frame[date_col], utc=True, errors="coerce")
        for column in required:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
        frame = frame.dropna(subset=[date_col, *required]).sort_values(date_col)
        close = frame["close"]
        if len(frame) < 40:
            return AgentAnalysis(
                task_id=task.task_id,
                agent_id=self.agent_id,
                agent_name=self.agent_name,
                phase=ResearchPhase.INTELLIGENCE,
                market=task.market.upper(),
                stance=Stance.INSUFFICIENT_DATA,
                summary=f"Only {len(frame)} valid candles; 40 are required for regime analysis.",
                confidence=0.0,
                limitations=["Insufficient history for the initial regime feature set."],
            )

        returns = close.pct_change(fill_method=None)
        efficiency = abs(float(close.iloc[-1] - close.iloc[-21])) / (
            float(close.diff().abs().tail(20).sum()) or 1e-12
        )
        sma20 = float(close.rolling(20).mean().iloc[-1])
        latest = float(close.iloc[-1])
        if efficiency >= 0.35 and latest > sma20:
            regime, stance = "trending_up", Stance.BULLISH
        elif efficiency >= 0.35 and latest < sma20:
            regime, stance = "trending_down", Stance.BEARISH
        else:
            regime, stance = "range_or_transition", Stance.NEUTRAL

        rolling_vol = returns.rolling(20).std().dropna()
        current_vol = float(rolling_vol.iloc[-1])
        median_vol = float(rolling_vol.median())
        volatility_state = (
            "elevated" if median_vol > 0 and current_vol > median_vol * 1.5 else "normal"
        )
        observed = frame[date_col].iloc[-1].to_pydatetime()
        evidence = EvidenceItem(
            evidence_id=f"regime:{task.market.upper()}:{task.task_id}",
            source="deterministic_ohlcv_regime_calculation",
            claim=(
                f"regime={regime}; efficiency_ratio={efficiency:.4f}; "
                f"volatility_state={volatility_state}; current_volatility={current_vol:.8g}"
            ),
            observed_at=observed,
            available_at=datetime.now(UTC),
            data_ref=f"market:{task.market.upper()}",
            methodology=(
                "20-bar directional efficiency, close versus SMA20, and current "
                "20-bar return volatility versus its in-sample median."
            ),
        )
        summary = (
            f"{task.market.upper()} regime: {regime}, {volatility_state} volatility; "
            f"efficiency ratio {efficiency:.3f}."
        )
        return AgentAnalysis(
            task_id=task.task_id,
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            phase=ResearchPhase.INTELLIGENCE,
            market=task.market.upper(),
            stance=stance,
            summary=summary,
            findings=[
                AgentFinding(
                    finding_id=f"regime-finding:{task.task_id}",
                    statement=summary,
                    stance=stance,
                    evidence_ids=[evidence.evidence_id],
                    caveats=["Regime labels are descriptive heuristics and are not forecasts."],
                )
            ],
            evidence=[evidence],
            confidence=0.6,
            limitations=[
                "Volatility comparison is relative to this supplied sample, "
                "not a long-term benchmark."
            ],
            model_version="deterministic-regime-v1",
        )
