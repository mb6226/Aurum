"""MEGA ingestion and deterministic market-data analysis pipeline."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

LOG = logging.getLogger("aurum.pipeline")
RAW_DIR = Path("data/raw")
PROCESSED_DIR = Path("data/processed")
REPORT_DIR = Path("reports")
PRICE_COLUMNS = {"open", "high", "low", "close", "volume"}


def load_tabular_files() -> pd.DataFrame:
    """Load CSV, gzip-compressed CSV, and Parquet files from the downloaded MEGA folder."""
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
            frame["source_file"] = str(path.relative_to(RAW_DIR))
            frames.append(frame)
        except Exception:
            LOG.exception("Could not read %s", path)
            raise
    if not frames:
        raise RuntimeError("No supported CSV, CSV.GZ, or Parquet files found in the MEGA download.")
    return pd.concat(frames, ignore_index=True, sort=False)


def normalize_and_analyze(frame: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Normalize common OHLCV columns and calculate baseline indicators."""
    frame = frame.copy()
    frame.columns = [str(column).strip().lower().replace(" ", "_") for column in frame.columns]
    aliases = {
        "timestamp": "date",
        "datetime": "date",
        "time": "date",
        "adj_close": "close",
    }
    rename_columns = {key: value for key, value in aliases.items() if key in frame.columns}
    frame = frame.rename(columns=rename_columns)
    if "date" in frame.columns:
        frame["date"] = pd.to_datetime(frame["date"], utc=True, errors="coerce")
        frame = frame.dropna(subset=["date"]).sort_values("date")
    numeric = PRICE_COLUMNS.intersection(frame.columns)
    for column in numeric:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    if "close" in frame.columns:
        frame = frame.dropna(subset=["close"]).copy()
        frame["return_1"] = frame["close"].pct_change()
        frame["sma_20"] = frame["close"].rolling(20, min_periods=5).mean()
        frame["sma_50"] = frame["close"].rolling(50, min_periods=10).mean()
        delta = frame["close"].diff()
        gain = delta.clip(lower=0).rolling(14, min_periods=5).mean()
        loss = (-delta.clip(upper=0)).rolling(14, min_periods=5).mean()
        rs = gain / loss.replace(0, pd.NA)
        frame["rsi_14"] = 100 - (100 / (1 + rs))
        frame["volatility_20"] = frame["return_1"].rolling(20, min_periods=5).std()
    summary: dict = {
        "generated_at": datetime.now(UTC).isoformat(),
        "rows": int(len(frame)),
        "columns": list(frame.columns),
        "sources": sorted(frame["source_file"].dropna().astype(str).unique().tolist())
        if "source_file" in frame
        else [],
    }
    if "close" in frame.columns and not frame.empty:
        latest = frame.iloc[-1]
        summary["latest_close"] = float(latest["close"])
        summary["market_regime"] = (
            "bullish"
            if pd.notna(latest.get("sma_20")) and latest["close"] > latest["sma_20"]
            else "bearish"
            if pd.notna(latest.get("sma_20"))
            else "undetermined"
        )
        summary["latest_rsi_14"] = (
            None if pd.isna(latest.get("rsi_14")) else float(latest["rsi_14"])
        )
    else:
        summary["market_regime"] = "undetermined"
    return frame, summary


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    data = load_tabular_files()
    analyzed, summary = normalize_and_analyze(data)
    analyzed.to_parquet(PROCESSED_DIR / "market_data.parquet", index=False)
    (REPORT_DIR / "daily_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    lines = [
        "# Aurum Market Intelligence Report",
        "",
        f"Generated: {summary['generated_at']}",
        f"Rows analyzed: {summary['rows']}",
        f"Market regime: {summary['market_regime']}",
        f"Latest close: {summary.get('latest_close', 'N/A')}",
        f"Latest RSI(14): {summary.get('latest_rsi_14', 'N/A')}",
        "",
        "## Data sources",
        *[f"- {source}" for source in summary["sources"]],
        "",
        "> Research output only; not investment advice or a trading signal.",
    ]
    (REPORT_DIR / "daily_report.md").write_text("\n".join(lines), encoding="utf-8")
    LOG.info("Pipeline complete: %s", summary)


if __name__ == "__main__":
    main()
