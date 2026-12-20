"""MEGA ingestion and deterministic multi-agent market-intelligence pipeline."""

from __future__ import annotations

import asyncio
import gc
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
from aurum.quantitative.quality import MarketDataQualityPolicy, market_data_quality_report
from aurum.quantitative.sessions import MarketSessionCalendar, session_gap_summary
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


def discover_tabular_sources() -> dict[str, list[Path]]:
    """Inventory supported raw files by market without loading their contents."""
    sources = {symbol: [] for symbol in sorted(EXPECTED_SYMBOLS)}
    unknown: list[str] = []
    for path in sorted(RAW_DIR.rglob("*")):
        if not path.is_file():
            continue
        name = path.name.lower()
        if not name.endswith((".csv", ".csv.gz", ".parquet", ".pq")):
            continue
        relative_source = str(path.relative_to(RAW_DIR))
        symbol = symbol_from_source(relative_source)
        if symbol not in EXPECTED_SYMBOLS:
            unknown.append(relative_source)
        else:
            sources[symbol].append(path)
    if unknown:
        raise RuntimeError("Unrecognized market source files: " + ", ".join(unknown))
    missing = [symbol for symbol, paths in sources.items() if not paths]
    if missing:
        raise RuntimeError("Missing expected market source files: " + ", ".join(missing))
    return sources


def load_tabular_files(symbol: str | None = None) -> pd.DataFrame:
    """Load raw files, optionally restricting memory use to one market."""
    frames: list[pd.DataFrame] = []
    for path in sorted(RAW_DIR.rglob("*")):
        if not path.is_file():
            continue
        name = path.name.lower()
        suffix = path.suffix.lower()
        if not name.endswith((".csv", ".csv.gz", ".parquet", ".pq")):
            continue
        relative_source = str(path.relative_to(RAW_DIR))
        source_symbol = symbol_from_source(relative_source)
        if symbol is not None and source_symbol != symbol.upper():
            continue
        if source_symbol not in EXPECTED_SYMBOLS:
            continue
        try:
            if name.endswith((".csv", ".csv.gz")):
                frame = pd.read_csv(path, compression="infer")
            elif suffix in {".parquet", ".pq"}:
                frame = pd.read_parquet(path)
            else:
                continue
            frame["source_file"] = relative_source
            frame["symbol"] = source_symbol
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
        label = f" for {symbol.upper()}" if symbol else ""
        raise RuntimeError(f"No supported CSV, CSV.GZ, or Parquet files found{label}.")
    return pd.concat(frames, ignore_index=True, sort=False)


def market_integrity_summary(
    frame: pd.DataFrame, calendar: MarketSessionCalendar | None = None
) -> dict[str, Any]:
    """Report candle defects and classify gaps only with an explicit session calendar."""
    required = ["open", "high", "low", "close", "volume"]
    missing_columns = sorted(set(required) - set(frame.columns))
    if "date" not in frame.columns:
        raise ValueError("Market integrity summary requires a normalized date column")
    dates = pd.to_datetime(frame["date"], utc=True, errors="coerce")
    valid_dates = dates.dropna().sort_values()
    intervals = valid_dates.diff().dropna()
    long_intervals = intervals[intervals > pd.Timedelta(minutes=1)]
    result: dict[str, Any] = {
        "rows": int(len(frame)),
        "missing_ohlcv_columns": missing_columns,
        "invalid_timestamp_rows": int(dates.isna().sum()),
        "duplicate_timestamp_rows": int(dates.duplicated().sum()),
        "interbar_intervals_over_one_minute": int(len(long_intervals)),
        "largest_interbar_interval_seconds": (
            float(long_intervals.max().total_seconds()) if not long_intervals.empty else None
        ),
        "gap_interpretation": (
            "Intervals over one minute are potential gaps only; market sessions, "
            "holidays, and source conventions are not calendar-adjusted."
        ),
    }
    result["session_analysis"] = (
        session_gap_summary(frame, calendar)
        if calendar is not None
        else {
            "status": "unconfigured",
            "interpretation": (
                "Potential gaps remain unclassified until vendor-specific sessions are configured."
            ),
        }
    )
    if not missing_columns:
        numeric = {column: pd.to_numeric(frame[column], errors="coerce") for column in required}
        invalid_mask = numeric["open"].isna()
        for column in required[1:]:
            invalid_mask |= numeric[column].isna()
        result["missing_or_non_numeric_ohlcv_rows"] = int(invalid_mask.sum())
        result["invalid_ohlc_bounds"] = int(
            (
                (numeric["high"] < numeric["open"])
                | (numeric["high"] < numeric["close"])
                | (numeric["high"] < numeric["low"])
                | (numeric["low"] > numeric["open"])
                | (numeric["low"] > numeric["close"])
                | (numeric["low"] > numeric["high"])
            ).sum()
        )
        result["nonpositive_close_rows"] = int((numeric["close"] <= 0).sum())
        result["negative_volume_rows"] = int((numeric["volume"] < 0).sum())
    return result


def normalize_and_analyze(frame: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Normalize OHLCV data and calculate indicators independently per symbol."""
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
    invalid_timestamp_rows = 0
    source_out_of_order_pairs = 0
    if "date" in frame.columns:
        parsed_date = pd.to_datetime(frame["date"], utc=True, errors="coerce")
        if "timestamp_utc" in frame.columns:
            parsed_fallback = pd.to_datetime(frame["timestamp_utc"], utc=True, errors="coerce")
            parsed_date = parsed_date.fillna(parsed_fallback)
        frame["date"] = parsed_date
        invalid_dates = int(frame["date"].isna().sum())
        invalid_timestamp_rows = invalid_dates
        if invalid_dates:
            LOG.warning("Dropping %s rows with unparseable dates", invalid_dates)
        frame = frame.dropna(subset=["date"])
        if "symbol" in frame.columns:
            source_deltas = frame.groupby("symbol", sort=False)["date"].diff()
            source_out_of_order_pairs = int((source_deltas < pd.Timedelta(0)).sum())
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
        # Preserve rows with invalid prices so the quality report and Data Agent can audit them.
        frame = frame.copy()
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
            "data_integrity": market_integrity_summary(market),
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
        "invalid_timestamp_rows_dropped": invalid_timestamp_rows,
        "source_out_of_order_pairs": source_out_of_order_pairs,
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
    quality_policy_raw = os.getenv("AURUM_MARKET_QUALITY_POLICIES_JSON", "").strip()
    quality_policies: dict[str, MarketDataQualityPolicy] = {}
    if quality_policy_raw:
        quality_policy_config = json.loads(quality_policy_raw)
        if not isinstance(quality_policy_config, dict):
            raise ValueError(
                "AURUM_MARKET_QUALITY_POLICIES_JSON must be a JSON object keyed by market symbol"
            )
        normalized_quality_config = {
            str(symbol).upper(): config for symbol, config in quality_policy_config.items()
        }
        unknown_quality_symbols = sorted(set(normalized_quality_config) - EXPECTED_SYMBOLS)
        if unknown_quality_symbols:
            raise ValueError(
                f"Unknown market symbols in quality policies: {unknown_quality_symbols}"
            )
        quality_policies = {
            symbol: MarketDataQualityPolicy(**config)
            for symbol, config in normalized_quality_config.items()
        }
    session_config_raw = os.getenv("AURUM_MARKET_SESSIONS_JSON", "").strip()
    session_calendars: dict[str, MarketSessionCalendar] = {}
    if session_config_raw:
        session_config = json.loads(session_config_raw)
        if not isinstance(session_config, dict):
            raise ValueError(
                "AURUM_MARKET_SESSIONS_JSON must be a JSON object keyed by market symbol"
            )
        normalized_session_config = {
            str(symbol).upper(): config for symbol, config in session_config.items()
        }
        unknown_calendar_symbols = sorted(set(normalized_session_config) - EXPECTED_SYMBOLS)
        if unknown_calendar_symbols:
            raise ValueError(
                f"Unknown market symbols in session configuration: {unknown_calendar_symbols}"
            )
        session_calendars = {
            symbol: MarketSessionCalendar.from_mapping(symbol, config)
            for symbol, config in normalized_session_config.items()
        }
    source_inventory = discover_tabular_sources()
    market_summaries: dict[str, dict[str, Any]] = {}
    dataset_snapshots: dict[str, dict[str, Any]] = {}
    source_files: list[str] = []
    columns: list[str] = []
    total_rows = 0
    pit_rows = 0
    non_pit_rows = 0
    availability_bases: dict[str, int] = {}
    market_dataset_dir = PROCESSED_DIR / "markets"
    market_dataset_dir.mkdir(parents=True, exist_ok=True)

    for symbol in sorted(EXPECTED_SYMBOLS):
        raw_market = load_tabular_files(symbol)
        analyzed, market_summary = normalize_and_analyze(raw_market)
        if market_summary["unknown_symbol_rows"]:
            raise RuntimeError(
                f"Unclassified rows found while processing {symbol}: "
                + ", ".join(market_summary["unknown_source_files"])
            )
        if set(market_summary["symbols"]) != {symbol}:
            raise RuntimeError(
                f"Expected only {symbol} in its source partition; found {market_summary['symbols']}"
            )
        data_integrity = market_integrity_summary(analyzed, calendar=session_calendars.get(symbol))
        market_summary["market_summaries"][symbol]["data_integrity"] = data_integrity
        market_summary["market_summaries"][symbol]["quality_report"] = market_data_quality_report(
            analyzed,
            calendar=session_calendars.get(symbol),
            policy=quality_policies.get(symbol),
            source_invalid_timestamp_rows=market_summary["invalid_timestamp_rows_dropped"],
            source_out_of_order_pairs=market_summary["source_out_of_order_pairs"],
            session_details=(
                data_integrity["session_analysis"] if symbol in session_calendars else None
            ),
        )
        parquet_path = market_dataset_dir / f"{symbol.lower()}.parquet"
        analyzed.to_parquet(parquet_path, index=False)
        dataset_snapshots[symbol] = create_dataset_snapshot(
            parquet_path,
            PROCESSED_DIR / "snapshots" / symbol.lower(),
            row_count=len(analyzed),
            symbols=[symbol],
            columns=list(analyzed.columns),
        )
        market_summaries.update(market_summary["market_summaries"])
        source_files.extend(market_summary["sources"])
        columns = list(analyzed.columns)
        total_rows += len(analyzed)
        pit_summary = market_summary["point_in_time_availability"] or {}
        pit_rows += int(pit_summary.get("pit_eligible_rows", 0))
        non_pit_rows += int(pit_summary.get("non_pit_rows", 0))
        for basis, count in pit_summary.get("availability_basis_counts", {}).items():
            availability_bases[basis] = availability_bases.get(basis, 0) + int(count)
        LOG.info(
            "Normalized %s independently: %s rows from %s files",
            symbol,
            len(analyzed),
            len(source_inventory[symbol]),
        )
        del raw_market, analyzed
        gc.collect()

    symbols = sorted(market_summaries)
    summary = {
        "generated_at": datetime.now(UTC).isoformat(),
        "rows": total_rows,
        "symbols": symbols,
        "missing_expected_symbols": sorted(EXPECTED_SYMBOLS - set(symbols)),
        "unknown_symbol_rows": 0,
        "unknown_source_files": [],
        "market_summaries": market_summaries,
        "columns": columns,
        "sources": sorted(set(source_files)),
        "dataset_snapshots": dataset_snapshots,
        "session_calendar_coverage": {
            "configured_markets": sorted(session_calendars),
            "unconfigured_markets": sorted(EXPECTED_SYMBOLS - set(session_calendars)),
            "configuration_source": "AURUM_MARKET_SESSIONS_JSON" if session_calendars else None,
        },
        "quality_policy_coverage": {
            "configured_markets": sorted(quality_policies),
            "default_policy_markets": sorted(EXPECTED_SYMBOLS - set(quality_policies)),
            "configuration_source": (
                "AURUM_MARKET_QUALITY_POLICIES_JSON" if quality_policies else None
            ),
        },
        "point_in_time_availability": {
            "rows": total_rows,
            "pit_eligible_rows": pit_rows,
            "non_pit_rows": non_pit_rows,
            "availability_basis_counts": availability_bases,
            "strict_pit_ready": bool(total_rows > 0 and pit_rows == total_rows),
        },
    }
    phase_a_reports = run_phase_a_reports(
        symbols,
        market_data=ParquetMarketDataProvider(market_dataset_dir),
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
