import pandas as pd

from aurum.agents.market import InMemoryMarketDataProvider
from aurum.pipeline import (
    EXPECTED_SYMBOLS,
    discover_tabular_sources,
    market_integrity_summary,
    normalize_and_analyze,
    run_phase_a_reports,
    symbol_from_source,
)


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


def test_pipeline_runs_eight_phase_a_agents_and_writes_a_report(tmp_path) -> None:
    dates = pd.date_range("2026-01-01", periods=80, freq="min", tz="UTC")
    close = pd.Series(range(100, 180), dtype=float)
    candles = pd.DataFrame(
        {
            "date": dates,
            "open": close - 0.2,
            "high": close + 1,
            "low": close - 1,
            "close": close,
            "volume": 10.0,
        }
    )
    results = run_phase_a_reports(
        ["DJ30"],
        market_data=InMemoryMarketDataProvider({"DJ30": candles}),
        report_dir=tmp_path / "phase_a",
        audit_database=tmp_path / "audit.sqlite",
    )

    assert results["DJ30"]["specialists"] == "8"
    assert results["DJ30"]["reviews"] == "56"
    assert (tmp_path / "phase_a" / "dj30_phase_a.md").is_file()
    assert (tmp_path / "phase_a" / "dj30_phase_a.json").is_file()
    report_text = (tmp_path / "phase_a" / "dj30_phase_a.md").read_text(encoding="utf-8")
    assert "Specialist findings" in report_text
    assert "Provider returned no news records" in report_text


def test_normalized_legacy_m1_data_is_not_marked_point_in_time_ready() -> None:
    frame = pd.DataFrame(
        {
            "date": pd.date_range("2026-01-01", periods=3, freq="min", tz="UTC"),
            "close": [100.0, 101.0, 102.0],
            "symbol": ["DJ30"] * 3,
            "source_file": ["M1/DJ30_M1_2026.csv.gz"] * 3,
        }
    )
    analyzed, summary = normalize_and_analyze(frame)

    assert analyzed["available_at"].isna().all()
    assert analyzed["availability_basis"].eq("unknown").all()
    assert not analyzed["pit_eligible"].any()
    assert summary["point_in_time_availability"]["strict_pit_ready"] is False
    assert summary["point_in_time_availability"]["non_pit_rows"] == 3


def test_normalization_reports_unrecognized_market_sources() -> None:
    frame = pd.DataFrame(
        {
            "date": pd.date_range("2026-01-01", periods=2, freq="min", tz="UTC"),
            "close": [10.0, 11.0],
            "symbol": ["UNKNOWN", "UNKNOWN"],
            "source_file": ["M1/UNMAPPED_M1_2026.csv.gz"] * 2,
        }
    )
    _, summary = normalize_and_analyze(frame)

    assert summary["unknown_symbol_rows"] == 2
    assert summary["unknown_source_files"] == ["M1/UNMAPPED_M1_2026.csv.gz"]


def test_market_integrity_summary_separates_potential_gaps_from_proven_missing_bars() -> None:
    frame = pd.DataFrame(
        {
            "date": pd.to_datetime(
                [
                    "2026-01-01T00:00:00Z",
                    "2026-01-01T00:01:00Z",
                    "2026-01-01T00:05:00Z",
                    "2026-01-01T00:06:00Z",
                ],
                utc=True,
            ),
            "open": [10.0, 10.1, 10.2, 10.3],
            "high": [10.5, 10.6, 10.7, 10.8],
            "low": [9.5, 9.6, 9.7, 9.8],
            "close": [10.2, 10.3, 10.4, 10.5],
            "volume": [1.0, 1.0, 1.0, 1.0],
        }
    )

    result = market_integrity_summary(frame)

    assert result["interbar_intervals_over_one_minute"] == 1
    assert result["largest_interbar_interval_seconds"] == 240.0
    assert "potential gaps only" in result["gap_interpretation"]


def test_discover_tabular_sources_groups_all_six_markets(tmp_path, monkeypatch) -> None:
    import aurum.pipeline as pipeline

    raw = tmp_path / "raw"
    (raw / "M1").mkdir(parents=True)
    (raw / "BTCUSD_M1").mkdir()
    names = [
        "DJ30_M1_2026.csv.gz",
        "EURUSD_M1_2026.csv.gz",
        "USDINDEX_M1_2026.csv.gz",
        "WTI_M1_2026.csv.gz",
        "XAUUSD_M1_2026.csv.gz",
    ]
    for name in names:
        (raw / "M1" / name).touch()
    (raw / "BTCUSD_M1" / "2026.csv.gz").touch()
    monkeypatch.setattr(pipeline, "RAW_DIR", raw)

    inventory = discover_tabular_sources()

    assert set(inventory) == EXPECTED_SYMBOLS
    assert all(len(paths) == 1 for paths in inventory.values())


def test_market_integrity_summary_counts_duplicates_and_ohlc_violations() -> None:
    frame = pd.DataFrame(
        {
            "date": pd.to_datetime(
                [
                    "2026-01-01T00:00:00Z",
                    "2026-01-01T00:00:00Z",
                    "2026-01-01T00:01:00Z",
                ],
                utc=True,
            ),
            "open": [10.0, 10.0, 10.0],
            "high": [11.0, 9.0, 11.0],
            "low": [9.0, 9.5, 9.0],
            "close": [10.5, 10.2, 10.5],
            "volume": [1.0, 1.0, 1.0],
        }
    )

    result = market_integrity_summary(frame)

    assert result["duplicate_timestamp_rows"] == 1
    assert result["invalid_ohlc_bounds"] == 1
    assert result["missing_or_non_numeric_ohlcv_rows"] == 0



def test_normalization_preserves_invalid_timestamp_count_for_quality_report() -> None:
    from aurum.quantitative.quality import market_data_quality_report

    frame = pd.DataFrame(
        {
            "date": ["2026-01-01T00:00:00Z", "not-a-timestamp", "2026-01-01T00:02:00Z"],
            "open": [10.0, 10.0, 10.0],
            "high": [11.0, 11.0, 11.0],
            "low": [9.0, 9.0, 9.0],
            "close": [10.5, 10.5, 10.5],
            "volume": [1.0, 1.0, 1.0],
            "symbol": ["DJ30"] * 3,
            "source_file": ["DJ30.csv.gz"] * 3,
        }
    )
    normalized, summary = normalize_and_analyze(frame)
    report = market_data_quality_report(
        normalized,
        source_invalid_timestamp_rows=summary["invalid_timestamp_rows_dropped"],
    )
    assert len(normalized) == 2
    assert summary["invalid_timestamp_rows_dropped"] == 1
    assert report["dimensions"]["timestamp_integrity"]["invalid_timestamp_rows"] == 1
    assert report["status"] == "blocked"



def test_normalization_preserves_invalid_ohlcv_rows_for_quality_audit() -> None:
    from aurum.quantitative.quality import market_data_quality_report

    frame = pd.DataFrame(
        {
            "date": pd.date_range("2026-01-01", periods=3, freq="min", tz="UTC"),
            "open": [10.0, 10.0, 10.0],
            "high": [11.0, 11.0, 11.0],
            "low": [9.0, 9.0, 9.0],
            "close": [10.5, float("nan"), 10.5],
            "volume": [1.0, 1.0, 1.0],
            "symbol": ["DJ30"] * 3,
            "source_file": ["DJ30.csv.gz"] * 3,
        }
    )
    normalized, _ = normalize_and_analyze(frame)
    report = market_data_quality_report(normalized)
    assert len(normalized) == 3
    assert report["dimensions"]["ohlcv_validity"]["invalid_rows"] == 1
    assert report["status"] == "blocked"



def test_normalization_preserves_raw_out_of_order_timestamp_count() -> None:
    from aurum.quantitative.quality import market_data_quality_report

    frame = pd.DataFrame(
        {
            "date": pd.to_datetime(
                ["2026-01-01T00:02:00Z", "2026-01-01T00:01:00Z", "2026-01-01T00:03:00Z"],
                utc=True,
            ),
            "open": [10.0, 10.0, 10.0],
            "high": [11.0, 11.0, 11.0],
            "low": [9.0, 9.0, 9.0],
            "close": [10.5, 10.5, 10.5],
            "volume": [1.0, 1.0, 1.0],
            "symbol": ["DJ30"] * 3,
            "source_file": ["DJ30.csv.gz"] * 3,
        }
    )
    normalized, summary = normalize_and_analyze(frame)
    report = market_data_quality_report(
        normalized,
        source_out_of_order_pairs=summary["source_out_of_order_pairs"],
    )
    assert normalized["date"].is_monotonic_increasing
    assert summary["source_out_of_order_pairs"] == 1
    assert report["dimensions"]["timestamp_integrity"]["out_of_order_pairs"] == 1
    assert report["status"] == "blocked"
