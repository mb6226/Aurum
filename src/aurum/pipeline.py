"""MEGA ingestion and deterministic multi-market analysis pipeline."""

from __future__ import annotations

import json
import logging
import re
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

LOG = logging.getLogger("aurum.pipeline")
RAW_DIR = Path("data/raw")
PROCESSED_DIR = Path("data/processed")
REPORT_DIR = Path("reports")
PRICE_COLUMNS = {"open", "high", "low", "close", "volume"}
EXPECTED_SYMBOLS = {"DJ30", "EURUSD", "USDINDEX", "WTI", "XAUUSD", "BTCUSD"}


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
    summary = {
        "generated_at": datetime.now(UTC).isoformat(),
        "rows": int(len(frame)),
        "symbols": symbols_found,
        "missing_expected_symbols": sorted(EXPECTED_SYMBOLS - set(symbols_found)),
        "market_summaries": market_summaries,
        "columns": list(frame.columns),
        "sources": sorted(frame["source_file"].dropna().astype(str).unique().tolist())
        if "source_file" in frame
        else [],
    }
    return frame, summary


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
    analyzed.to_parquet(PROCESSED_DIR / "market_data.parquet", index=False)
    (REPORT_DIR / "daily_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    lines = [
        "# Aurum Market Intelligence Report",
        "",
        f"Generated: {summary['generated_at']}",
        f"Rows analyzed: {summary['rows']}",
        f"Markets analyzed: {len(summary['symbols'])}",
        "",
        "## Per-market summary",
        "| Symbol | Rows | First date | Last date | Latest close | Latest RSI(14) |",
        "|---|---:|---|---|---:|---:|",
    ]
    for symbol, market in summary["market_summaries"].items():
        lines.append(
            f"| {symbol} | {market['rows']} | {market['first_date'] or 'N/A'} | "
            f"{market['last_date'] or 'N/A'} | {market['latest_close'] or 'N/A'} | "
            f"{market['latest_rsi_14'] if market['latest_rsi_14'] is not None else 'N/A'} |"
        )
    lines.extend(
        [
            "",
            "## Data sources",
            *[f"- {source}" for source in summary["sources"]],
            "",
            "> Research output only; not investment advice or a trading signal.",
        ]
    )
    (REPORT_DIR / "daily_report.md").write_text("\n".join(lines), encoding="utf-8")
    LOG.info("Pipeline complete: %s", summary)


if __name__ == "__main__":
    main()
