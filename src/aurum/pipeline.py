"""MEGA ingestion and deterministic multi-agent market-intelligence pipeline."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from aurum.agents.audit_store import AuditStore
from aurum.agents.context import MacroRecord, NewsRecord
from aurum.agents.contracts import ResearchPhase, ResearchTask
from aurum.agents.market import MarketDataProvider, ParquetMarketDataProvider
from aurum.agents.phase_a import build_phase_a_agents
from aurum.agents.runtime import ResearchRuntime
from aurum.quantitative.availability import (
    annotate_point_in_time_availability,
    availability_quality_summary,
)
from aurum.quantitative.snapshots import create_dataset_snapshot

LOG = logging.getLogger("aurum.pipeline")
RAW_DIR = Path("data/raw")
PROCESSED_DIR = Path("data/processed")
REPORT_DIR = Path("reports")
PRICE_COLUMNS = {"open", "high", "low", "close", "volume"}
EXPECTED_SYMBOLS = {"DJ30", "EURUSD", "USDINDEX", "WTI", "XAUUSD", "BTCUSD"}


class _EmptyNewsProvider:
    """Explicit placeholder until a production news source is configured."""

    def fetch(self, market: str) -> list[NewsRecord]:
        return []


class _EmptyMacroProvider:
    """Explicit placeholder until a production macro source is configured."""

    def fetch(self, market: str) -> list[MacroRecord]:
        return []


class _EmptySentimentProvider:
    """Explicit placeholder until a source-attributed sentiment feed is configured."""

    def fetch(self, market: str) -> list[Any]:
        return []


def symbol_from_source(source_file: str) -> str:
    """Infer a market symbol from the known MEGA folder and filename layouts."""
    parts = Path(source_file).parts
    if not parts:
        return "UNKNOWN"
    normalized_parts = [part.upper() for part in parts]
    if "BTCUSD_M1" in normalized_parts:
        return "BTCUSD"
    filename = Path(parts[-1]).name.upper()
    match = re.match(r"(DJ30|EURUSD|USDINDEX|WTI|XAUUSD)_M1_", filename)
    if match:
        return match.group(1)
    match = re.match(r"([A-Z0-9]+)_", filename)
    if match and match.group(1) in EXPECTED_SYMBOLS:
        return match.group(1)
    return "UNKNOWN"


def load_tabular_files() -> pd.DataFrame:
    """Load CSV, gzip-compressed CSV, and Parquet files recursively."""
    frames: list[pd.DataFrame] = []
    for path in sorted(RAW_DIR.rglob("*")):
        if not path.is_file():
            continue
        name = path.name.lower()
        suffix = path.suffix.lower()
        try:
            if name.endswith((".csv", ".csv.gz")):
                frame = pd.read_csv(path, compression="infer")
            elif suffix in {".parquet", ".pq"}:
                frame = pd.read_parquet(path)
            else:
                continue
            relative_source = str(path.relative_to(RAW_DIR))
            frame["source_file"] = relative_source
            frame["symbol"] = symbol_from_source(relative_source)
            LOG.info(
                "Loaded %s: %s rows, columns=%s",
                relative_source,
                len(frame),
                list(frame.columns),
            )
            frames.append(frame)
        except Exception:
            LOG.exception("Could not read %s", path)
            raise
    if not frames:
        raise RuntimeError("No supported CSV, CSV.GZ, or Parquet files found in the MEGA download.")
    return pd.concat(frames, ignore_index=True, sort=False)


def normalize_and_analyze(frame: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Normalize OHLCV data and calculate indicators independently per symbol."""
    frame = frame.copy()
    frame.columns = [str(column).strip().lower().replace(" ", "_") for column in frame.columns]
    aliases = {
        "timestamp": "date",
        "timestamp_utc": "date",
        "datetime": "date",
        "time": "date",
        "time_utc": "date",
        "adj_close": "close",
    }
    for source, target in aliases.items():
        if source in frame.columns and target not in frame.columns:
            frame = frame.rename(columns={source: target})
            break
    if "date" in frame.columns:
        parsed_date = pd.to_datetime(frame["date"], utc=True, errors="coerce")
        if "timestamp_utc" in frame.columns:
            parsed_fallback = pd.to_datetime(frame["timestamp_utc"], utc=True, errors="coerce")
            parsed_date = parsed_date.fillna(parsed_fallback)
        frame["date"] = parsed_date
        invalid_dates = int(frame["date"].isna().sum())
        if invalid_dates:
            LOG.warning("Dropping %s rows with unparseable dates", invalid_dates)
        frame = frame.dropna(subset=["date"])
    if "date" in frame.columns:
        frame = annotate_point_in_time_availability(
            frame,
            timestamp_column="date",
            availability_column="available_at",
            source_availability_semantics=os.getenv("AURUM_SOURCE_AVAILABILITY_SEMANTICS"),
        )
    numeric = PRICE_COLUMNS.intersection(frame.columns)
    for column in numeric:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    if "close" in frame.columns:
        frame = frame.dropna(subset=["close"]).copy()
        frame = frame.sort_values(["symbol", "date"] if "date" in frame else ["symbol"])
        grouped = frame.groupby("symbol", sort=False)["close"]
        frame["return_1"] = grouped.pct_change(fill_method=None)
        frame["sma_20"] = grouped.transform(lambda values: values.rolling(20, min_periods=5).mean())
        frame["sma_50"] = grouped.transform(
            lambda values: values.rolling(50, min_periods=10).mean()
        )
        delta = grouped.diff()
        gain = (
            delta.clip(lower=0)
            .groupby(frame["symbol"])
            .transform(lambda values: values.rolling(14, min_periods=5).mean())
        )
        loss = (
            (-delta.clip(upper=0))
            .groupby(frame["symbol"])
            .transform(lambda values: values.rolling(14, min_periods=5).mean())
        )
        rs = gain / loss.replace(0, float("nan"))
        rsi = 100 - (100 / (1 + rs))
        rsi = rsi.mask((loss == 0) & (gain > 0), 100.0)
        rsi = rsi.mask((loss == 0) & (gain == 0), 50.0)
        frame["rsi_14"] = rsi
        frame["volatility_20"] = frame.groupby("symbol", sort=False)["return_1"].transform(
            lambda values: values.rolling(20, min_periods=5).std()
        )

    market_summaries = {}
    for symbol, market in frame.groupby("symbol", sort=True):
        market = market.sort_values("date") if "date" in market else market
        latest = market.iloc[-1]
        market_summaries[str(symbol)] = {
            "rows": int(len(market)),
            "first_date": market["date"].min().isoformat() if "date" in market else None,
            "last_date": market["date"].max().isoformat() if "date" in market else None,
            "source_files": sorted(market["source_file"].dropna().astype(str).unique().tolist()),
            "latest_close": (
                float(latest["close"]) if "close" in market and pd.notna(latest["close"]) else None
            ),
            "latest_rsi_14": (
                float(latest["rsi_14"])
                if "rsi_14" in market and pd.notna(latest["rsi_14"])
                else None
            ),
        }
    symbols_found = sorted(frame["symbol"].dropna().astype(str).unique().tolist())
    unknown_rows = frame[~frame["symbol"].isin(EXPECTED_SYMBOLS)]
    summary = {
        "generated_at": datetime.now(UTC).isoformat(),
        "rows": int(len(frame)),
        "symbols": symbols_found,
        "missing_expected_symbols": sorted(EXPECTED_SYMBOLS - set(symbols_found)),
        "unknown_symbol_rows": int(len(unknown_rows)),
        "unknown_source_files": sorted(
            unknown_rows["source_file"].dropna().astype(str).unique().tolist()
        )
        if "source_file" in unknown_rows
        else [],
        "market_summaries": market_summaries,
        "columns": list(frame.columns),
        "point_in_time_availability": availability_quality_summary(frame)
        if {"availability_basis", "pit_eligible"}.issubset(frame.columns)
        else None,
        "sources": sorted(frame["source_file"].dropna().astype(str).unique().tolist())
        if "source_file" in frame
        else [],
    }
    return frame, summary


def run_phase_a_reports(
    symbols: list[str],
    *,
    market_data: MarketDataProvider,
    report_dir: str | Path,
    audit_database: str | Path,
) -> dict[str, dict[str, str]]:
    """Run all eight Phase A specialists and render one audited report per market."""
    output_dir = Path(report_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    store = AuditStore(audit_database)
    results: dict[str, dict[str, str]] = {}
    for symbol in symbols:
        generated_at = datetime.now(UTC)
        task = ResearchTask(
            task_id=f"phase-a-{symbol.lower()}-{generated_at:%Y%m%dT%H%M%S%fZ}",
            phase=ResearchPhase.INTELLIGENCE,
            objective=(
                "Produce an evidence-backed M1 market intelligence briefing. "
                "Identify data quality, technical conditions, market regime, and "
                "available news, macro, sentiment, and fundamental context."
            ),
            market=symbol,
            horizon="Latest available M1 history",
        )
        runtime = ResearchRuntime(
            build_phase_a_agents(
                market_data=market_data,
                news=_EmptyNewsProvider(),
                macro=_EmptyMacroProvider(),
                sentiment=_EmptySentimentProvider(),
            ),
            store,
        )
        result = asyncio.run(runtime.run_detailed(task))
        json_path = output_dir / f"{symbol.lower()}_phase_a.json"
        markdown_path = output_dir / f"{symbol.lower()}_phase_a.md"
        json_path.write_text(json.dumps(result.report, indent=2), encoding="utf-8")
        markdown_path.write_text(result.markdown_report, encoding="utf-8")
        results[symbol] = {
            "status": result.report["report_status"],
            "json": str(json_path),
            "markdown": str(markdown_path),
            "task_id": task.task_id,
            "specialists": str(len(result.analyses)),
            "reviews": str(len(result.reviews)),
        }
        LOG.info(
            "Phase A report complete for %s: %s specialists, %s peer reviews, status=%s",
            symbol,
            len(result.analyses),
            len(result.reviews),
            result.report["report_status"],
        )
    return results


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    data = load_tabular_files()
    analyzed, summary = normalize_and_analyze(data)
    if summary["missing_expected_symbols"]:
        raise RuntimeError(
            "Missing expected markets after ingestion: "
            + ", ".join(summary["missing_expected_symbols"])
            + ". Check source CSV date columns and downloaded files."
        )
    if summary["unknown_symbol_rows"]:
        raise RuntimeError(
            f"Found {summary['unknown_symbol_rows']} rows from unrecognized market files: "
            + ", ".join(summary["unknown_source_files"])
            + ". Refusing to mix unclassified data into the six-market dataset."
        )
    parquet_path = PROCESSED_DIR / "market_data.parquet"
    analyzed.to_parquet(parquet_path, index=False)
    snapshot_manifest = create_dataset_snapshot(
        parquet_path,
        PROCESSED_DIR / "snapshots",
        row_count=len(analyzed),
        symbols=summary["symbols"],
        columns=list(analyzed.columns),
    )
    summary["dataset_snapshot"] = snapshot_manifest
    phase_a_reports = run_phase_a_reports(
        summary["symbols"],
        market_data=ParquetMarketDataProvider(parquet_path),
        report_dir=REPORT_DIR / "phase_a",
        audit_database=REPORT_DIR / "aurum_audit.sqlite",
    )
    summary["phase_a_reports"] = phase_a_reports
    (REPORT_DIR / "daily_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    lines = [
        "# Aurum Market Intelligence Report",
        "",
        f"Generated: {summary['generated_at']}",
        f"Rows analyzed: {summary['rows']}",
        f"Markets analyzed: {len(summary['symbols'])}",
        "",
        "## Per-market summary",
        (
            "| Symbol | Rows | First date | Last date | Latest close | "
            "Latest RSI(14) | Phase A report |"
        ),
        "|---|---:|---|---|---:|---:|---|",
    ]
    for symbol, market in summary["market_summaries"].items():
        report = phase_a_reports[symbol]
        lines.append(
            f"| {symbol} | {market['rows']} | {market['first_date'] or 'N/A'} | "
            f"{market['last_date'] or 'N/A'} | {market['latest_close'] or 'N/A'} | "
            f"{market['latest_rsi_14'] if market['latest_rsi_14'] is not None else 'N/A'} | "
            f"[{report['status']}]({Path(report['markdown']).relative_to(REPORT_DIR)}) |"
        )
    lines.extend(
        [
            "",
            "## Data sources",
            *[f"- {source}" for source in summary["sources"]],
            "",
            "## Phase A coverage",
            "Eight independent specialists run per market: Data, News, Event Detection, Macro, "
            "Technical, Sentiment, Market Regime, and Fundamental. Missing provider feeds are "
            "explicitly reported as insufficient data; no values are fabricated.",
            "",
            "> Research output only; not investment advice or a trading signal.",
        ]
    )
    (REPORT_DIR / "daily_report.md").write_text("\n".join(lines), encoding="utf-8")
    LOG.info("Pipeline complete: %s", summary)


if __name__ == "__main__":
    main()
