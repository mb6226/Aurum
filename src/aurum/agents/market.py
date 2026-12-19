"""Deterministic Phase A market-data and technical-analysis specialists."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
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

_REQUIRED_OHLCV = {"open", "high", "low", "close", "volume"}


class MarketDataProvider(Protocol):
    """Read-only source of normalized market candles."""

    def load(self, market: str) -> pd.DataFrame: ...


class InMemoryMarketDataProvider:
    """Small deterministic provider for tests, demos, and offline research."""

    def __init__(self, markets: dict[str, pd.DataFrame]) -> None:
        self._markets = {key.upper(): value.copy() for key, value in markets.items()}

    def load(self, market: str) -> pd.DataFrame:
        try:
            return self._markets[market.upper()].copy()
        except KeyError as exc:
            raise ValueError(f"No market data registered for {market!r}") from exc


class ParquetMarketDataProvider:
    """Read one market's normalized candles from the pipeline's Parquet dataset."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def load(self, market: str) -> pd.DataFrame:
        if not self.path.is_file():
            raise FileNotFoundError(f"Market dataset not found: {self.path}")
        frame = pd.read_parquet(self.path)
        frame.columns = [str(column).strip().lower() for column in frame.columns]
        if "symbol" not in frame.columns:
            raise ValueError("Parquet market dataset must contain a symbol column")
        selected = frame.loc[
            frame["symbol"].astype(str).str.upper() == market.upper()
        ].copy()
        if selected.empty:
            available = sorted(frame["symbol"].dropna().astype(str).str.upper().unique())
            raise ValueError(
                f"No candles found for {market.upper()}; available markets: {available}"
            )
        aliases = {
            "timestamp": "date",
            "timestamp_utc": "date",
            "datetime": "date",
            "time": "date",
            "time_utc": "date",
        }
        for source, target in aliases.items():
            if source in selected.columns and target not in selected.columns:
                selected = selected.rename(columns={source: target})
                break
        date_column = "date" if "date" in selected.columns else "timestamp"
        if date_column in selected.columns:
            selected[date_column] = pd.to_datetime(
                selected[date_column], utc=True, errors="coerce"
            )
            selected = selected.dropna(subset=[date_column]).sort_values(date_column)
        return selected.reset_index(drop=True)


class _MarketAgent:
    agent_id: str
    agent_name: str

    async def review(self, task: ResearchTask, target: AgentAnalysis) -> PeerReview:
        evidence_ids = {item.evidence_id for item in target.evidence}
        dangling = sorted(
            {
                evidence_id
                for finding in target.findings
                for evidence_id in finding.evidence_ids
                if evidence_id not in evidence_ids
            }
        )
        return PeerReview(
            task_id=task.task_id,
            reviewer_agent_id=self.agent_id,
            target_agent_id=target.agent_id,
            verdict=ReviewVerdict.REQUEST_EVIDENCE if dangling else ReviewVerdict.ACCEPT,
            rationale=(
                "Some findings cite evidence IDs absent from the analysis."
                if dangling
                else "Finding-to-evidence references are internally consistent."
            ),
            missing_evidence=dangling,
        )


class DataQualityAgent(_MarketAgent):
    """Validate candle integrity; it does not invent or repair missing observations."""

    agent_id = "data"
    agent_name = "Data Agent"

    def __init__(self, provider: MarketDataProvider) -> None:
        self.provider = provider

    async def analyze(self, task: ResearchTask) -> AgentAnalysis:
        if not task.market:
            raise ValueError("Data Agent requires task.market")
        frame = self.provider.load(task.market)
        frame.columns = [str(column).strip().lower() for column in frame.columns]
        missing = sorted(_REQUIRED_OHLCV - set(frame.columns))
        issues: list[str] = []
        if missing:
            issues.append(f"Missing OHLCV columns: {', '.join(missing)}")
        if "date" not in frame.columns and "timestamp" not in frame.columns:
            issues.append("Missing date/timestamp column")
        if not missing and {"date", "timestamp"}.intersection(frame.columns):
            for column in _REQUIRED_OHLCV:
                frame[column] = pd.to_numeric(frame[column], errors="coerce")
                if frame[column].isna().any():
                    issues.append(f"{column} contains null or non-numeric values")
            date_column = "date" if "date" in frame.columns else "timestamp"
            dates = pd.to_datetime(frame[date_column], utc=True, errors="coerce")
            if dates.isna().any():
                issues.append("Date column contains invalid timestamps")
            if dates.duplicated().any():
                issues.append("Duplicate candle timestamps detected")
            if not dates.is_monotonic_increasing:
                issues.append("Candle timestamps are not sorted ascending")
            if not missing:
                invalid_ohlc = (
                    (frame["high"] < frame[["open", "close", "low"]].max(axis=1))
                    | (frame["low"] > frame[["open", "close", "high"]].min(axis=1))
                    | (frame["volume"] < 0)
                )
                if invalid_ohlc.any():
                    issues.append(f"{int(invalid_ohlc.sum())} candles violate OHLCV constraints")

        now = datetime.now(UTC)
        observed = None
        if "date" in frame.columns or "timestamp" in frame.columns:
            col = "date" if "date" in frame.columns else "timestamp"
            parsed = pd.to_datetime(frame[col], utc=True, errors="coerce").dropna()
            if not parsed.empty:
                observed = parsed.max().to_pydatetime()
        evidence = EvidenceItem(
            evidence_id=f"data-quality:{task.market.upper()}:{task.task_id}",
            source="injected_market_data_provider",
            claim=f"Validated {len(frame)} candle rows for {task.market.upper()}; "
            f"{len(issues)} data-quality issue(s) found.",
            observed_at=observed,
            available_at=now,
            data_ref=f"market:{task.market.upper()}",
            methodology="OHLCV schema, timestamp, duplicate, ordering, and candle-bound checks.",
        )
        stance = (
            Stance.INSUFFICIENT_DATA
            if missing or not len(frame)
            else (Stance.MIXED if issues else Stance.NEUTRAL)
        )
        return AgentAnalysis(
            task_id=task.task_id,
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            phase=ResearchPhase.INTELLIGENCE,
            market=task.market.upper(),
            stance=stance,
            summary=f"Data quality check processed {len(frame)} rows with {len(issues)} issue(s).",
            findings=[
                AgentFinding(
                    finding_id=f"data-quality-finding:{task.task_id}",
                    statement="Market data quality assessment completed.",
                    stance=stance,
                    evidence_ids=[evidence.evidence_id],
                    caveats=issues,
                )
            ],
            evidence=[evidence],
            confidence=1.0 if not issues else max(0.2, 1.0 - 0.15 * len(issues)),
            limitations=issues,
        )


class TechnicalAnalysisAgent(_MarketAgent):
    """Calculate transparent trend, RSI, and realized-volatility summaries."""

    agent_id = "technical"
    agent_name = "Technical Agent"

    def __init__(self, provider: MarketDataProvider) -> None:
        self.provider = provider

    async def analyze(self, task: ResearchTask) -> AgentAnalysis:
        if not task.market:
            raise ValueError("Technical Agent requires task.market")
        frame = self.provider.load(task.market)
        frame.columns = [str(column).strip().lower() for column in frame.columns]
        if not _REQUIRED_OHLCV.issubset(frame.columns) or not (
            {"date", "timestamp"} & set(frame.columns)
        ):
            raise ValueError("Technical Agent requires date/timestamp and complete OHLCV columns")
        date_column = "date" if "date" in frame.columns else "timestamp"
        frame[date_column] = pd.to_datetime(frame[date_column], utc=True, errors="coerce")
        frame["close"] = pd.to_numeric(frame["close"], errors="coerce")
        frame = frame.dropna(subset=[date_column, "close"]).sort_values(date_column)
        if len(frame) < 20:
            return AgentAnalysis(
                task_id=task.task_id,
                agent_id=self.agent_id,
                agent_name=self.agent_name,
                phase=ResearchPhase.INTELLIGENCE,
                market=task.market.upper(),
                stance=Stance.INSUFFICIENT_DATA,
                summary=f"Only {len(frame)} valid candles; at least 20 are required.",
                confidence=0.0,
                limitations=["Insufficient history for the initial technical feature set."],
            )

        close = frame["close"]
        sma20 = close.rolling(20, min_periods=20).mean().iloc[-1]
        sma50 = close.rolling(50, min_periods=50).mean().iloc[-1] if len(close) >= 50 else None
        delta = close.diff()
        avg_gain = delta.clip(lower=0).rolling(14, min_periods=14).mean().iloc[-1]
        avg_loss = (-delta.clip(upper=0)).rolling(14, min_periods=14).mean().iloc[-1]
        rsi = (
            100.0
            if avg_loss == 0 and avg_gain > 0
            else (50.0 if avg_loss == 0 else 100.0 - 100.0 / (1.0 + avg_gain / avg_loss))
        )
        returns = close.pct_change(fill_method=None)
        volatility = returns.rolling(20, min_periods=20).std().iloc[-1]
        latest_close = float(close.iloc[-1])
        stance = (
            Stance.BULLISH
            if latest_close > sma20 and rsi >= 50
            else (Stance.BEARISH if latest_close < sma20 and rsi < 50 else Stance.NEUTRAL)
        )
        now = datetime.now(UTC)
        observed = frame[date_column].iloc[-1].to_pydatetime()
        evidence = EvidenceItem(
            evidence_id=f"technical:{task.market.upper()}:{task.task_id}",
            source="deterministic_ohlcv_calculation",
            claim=f"close={latest_close:.8g}, sma20={sma20:.8g}, rsi14={rsi:.4f}, "
            f"volatility20={float(volatility):.8g}",
            observed_at=observed,
            available_at=now,
            data_ref=f"market:{task.market.upper()}",
            methodology="SMA(20), RSI(14) using rolling mean gains/losses, and 20-bar return std.",
        )
        summary = (
            f"{task.market.upper()} technical stance {stance.value}: close {latest_close:.8g}, "
            f"SMA20 {sma20:.8g}, RSI14 {rsi:.2f}, 20-bar volatility {volatility:.6g}."
        )
        if sma50 is not None:
            summary += f" SMA50 {sma50:.8g}."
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
                    finding_id=f"technical-finding:{task.task_id}",
                    statement=summary,
                    stance=stance,
                    evidence_ids=[evidence.evidence_id],
                    caveats=["Technical indicators are descriptive, not predictive guarantees."],
                )
            ],
            evidence=[evidence],
            confidence=0.65,
            limitations=["No news, macro, order-flow, or fundamental inputs were used."],
        )
