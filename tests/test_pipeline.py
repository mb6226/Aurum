import pandas as pd

from aurum.pipeline import EXPECTED_SYMBOLS, normalize_and_analyze, symbol_from_source


def test_symbol_from_mega_paths() -> None:
    assert symbol_from_source("M1/DJ30_M1_2013.csv.gz") == "DJ30"
    assert symbol_from_source("M1/EURUSD_M1_2003.csv.gz") == "EURUSD"
    assert symbol_from_source("M1/USDINDEX_M1_2017.csv.gz") == "USDINDEX"
    assert symbol_from_source("M1/WTI_M1_2011.csv.gz") == "WTI"
    assert symbol_from_source("M1/XAUUSD_M1_2003.csv.gz") == "XAUUSD"
    assert symbol_from_source("BTCUSD_M1/2012.csv.gz") == "BTCUSD"
    assert symbol_from_source("TraderSI/BTCUSD_M1/2012.csv.gz") == "BTCUSD"
    assert symbol_from_source("TraderSI/M1/DJ30_M1_2013.csv.gz") == "DJ30"


def test_expected_six_markets_are_configured() -> None:
    assert EXPECTED_SYMBOLS == {"DJ30", "EURUSD", "USDINDEX", "WTI", "XAUUSD", "BTCUSD"}


def test_indicators_are_calculated_per_symbol() -> None:
    frame = pd.DataFrame(
        {
            "date": pd.date_range("2026-01-01", periods=6, freq="min").tolist() * 2,
            "close": [10, 11, 12, 13, 14, 15, 100, 101, 102, 103, 104, 105],
            "symbol": ["AAA"] * 6 + ["BBB"] * 6,
            "source_file": ["a.csv"] * 6 + ["b.csv"] * 6,
        }
    )
    analyzed, summary = normalize_and_analyze(frame)
    assert analyzed.groupby("symbol")["return_1"].nth(0).isna().all()
    assert summary["symbols"] == ["AAA", "BBB"]
    assert summary["market_summaries"]["AAA"]["rows"] == 6


def test_timestamp_utc_is_used_when_date_is_absent() -> None:
    frame = pd.DataFrame(
        {
            "timestamp_utc": ["2026-01-01T00:00:00Z", "2026-01-01T00:01:00Z"],
            "close": [10, 11],
            "symbol": ["DJ30", "DJ30"],
            "source_file": ["a.csv", "a.csv"],
        }
    )
    analyzed, summary = normalize_and_analyze(frame)
    assert "date" in analyzed.columns
    assert summary["market_summaries"]["DJ30"]["rows"] == 2
