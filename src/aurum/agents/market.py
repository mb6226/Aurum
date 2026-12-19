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
        self._cached_frames: dict[str, pd.DataFrame] = {}

    def load(self, market: str) -> pd.DataFrame:
        symbol = market.upper()
        dataset_path = (
            self.path / f"{symbol.lower()}.parquet" if self.path.is_dir() else self.path
        )
        if not dataset_path.is_file():
            raise FileNotFoundError(f"Market dataset not found: {dataset_path}")
        if symbol not in self._cached_frames:
            frame = pd.read_parquet(dataset_path)
            frame.columns = [str(column).strip().lower() for column in frame.columns]
            if "symbol" not in frame.columns:
                raise ValueError("Parquet market dataset must contain a symbol column")
            self._cached_frames = {symbol: frame}
        cached = self._cached_frames[symbol]
        selected = cached.loc[cached["symbol"].astype(str).str.upper() == symbol].copy()
        if selected.empty:
            available = sorted(cached["symbol"].dropna().astype(str).str.upper().unique())
            raise ValueError(
                f"No candles found for {symbol}; available markets in "
                f"{dataset_path.name}: {available}"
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
            selected[date_column] = pd.to_datetime(selected[date_column], utc=True, errors="coerce")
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
        if missing:
            raise ValueError(f"Market data is missing required OHLCV columns: {missing}")
        date_column = "date" if "date" in frame.columns else "timestamp"
        if date_column not in frame.columns:
            raise ValueError("Market data requires date or timestamp")
        frame[date_column] = pd.to_datetime(frame[date_column], utc=True, errors="coerce")
        for column in _REQUIRED_OHLCV:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
        invalid_mask = frame[date_column].isna()
        for column in _REQUIRED_OHLCV:
            invalid_mask |= frame[column].isna()
        invalid = int(invalid_mask.sum())
        duplicates = int(frame[date_column].duplicated().sum())
        unsorted = not frame[date_column].is_monotonic_increasing
        invalid_bounds = int(
            (
                (frame["high"] < frame["open"])
                | (frame["high"] < frame["close"])
                | (frame["high"] < frame["low"])
                | (frame["low"] > frame["open"])
                | (frame["low"] > frame["close"])
                | (frame["low"] > frame["high"])
            ).sum()
        )
        negative_volume = int((frame["volume"] < 0).sum())
        passed = (
            invalid == 0
            and duplicates == 0
            and not unsorted
            and invalid_bounds == 0
            and negative_volume == 0
        )
        observed = frame[date_column].max()
        evidence = EvidenceItem(
            evidence_id=f"data-quality:{task.market.upper()}:{task.task_id}",
            source="normalized_market_dataset",
            claim=(
                f"rows={len(frame)}; invalid_rows={invalid}; duplicate_timestamps={duplicates}; "
                f"timestamps_unsorted={unsorted}; invalid_candle_bounds={invalid_bounds}; "
                f"negative_volume={negative_volume}"
            ),
            observed_at=observed.to_pydatetime() if pd.notna(observed) else None,
            available_at=datetime.now(UTC),
            data_ref=f"market:{task.market.upper()}",
            methodology=(
                "Deterministic OHLCV schema, timestamp, duplicate, order, and bounds checks."
            ),
        )
        stance = Stance.NEUTRAL if passed else Stance.MIXED
        summary = (
            f"Data quality for {task.market.upper()}: {'passed' if passed else 'issues found'} "
            f"across {len(frame)} rows."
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
                    finding_id=f"data-finding:{task.task_id}",
                    statement=summary,
                    stance=stance,
                    evidence_ids=[evidence.evidence_id],
                    caveats=["Quality checks do not prove source accuracy or completeness."],
                )
            ],
            evidence=[evidence],
            confidence=0.9 if passed else 0.4,
            limitations=(
                []
                if passed
                else ["OHLCV constraints, timestamp integrity, or volume validation failed."]
            ),
        )


class TechnicalAnalysisAgent(_MarketAgent):
    """Calculate basic descriptive indicators from normalized OHLCV history."""

    agent_id = "technical"
    agent_name = "Technical Analysis Agent"

    def __init__(self, provider: MarketDataProvider) -> None:
        self.provider = provider

    async def analyze(self, task: ResearchTask) -> AgentAnalysis:
        if not task.market:
            raise ValueError("Technical Agent requires task.market")
        frame = self.provider.load(task.market)
        frame.columns = [str(column).strip().lower() for column in frame.columns]
        date_column = "date" if "date" in frame.columns else "timestamp"
        if date_column not in frame.columns or "close" not in frame.columns:
            raise ValueError("Technical Agent requires a timestamp and close column")
        frame = frame[[date_column, "close"]].copy()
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
