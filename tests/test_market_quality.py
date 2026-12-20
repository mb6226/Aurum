from datetime import time

import pandas as pd
import pytest

from aurum.quantitative.quality import MarketDataQualityPolicy, market_data_quality_report
from aurum.quantitative.sessions import MarketSessionCalendar, SessionWindow


def bars() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "date": pd.to_datetime(
                ["2026-01-05T09:00:00Z", "2026-01-05T09:01:00Z", "2026-01-05T09:02:00Z"],
                utc=True,
            ),
            "open": [10.0, 10.1, 10.2],
            "high": [10.5, 10.6, 10.7],
            "low": [9.5, 9.6, 9.7],
            "close": [10.2, 10.3, 10.4],
            "volume": [1.0, 1.0, 1.0],
            "availability_basis": ["unknown"] * 3,
            "pit_eligible": [False] * 3,
        }
    )


def full_day_calendar() -> MarketSessionCalendar:
    return MarketSessionCalendar(
        symbol="TEST",
        timezone_name="UTC",
        sessions=(SessionWindow(time(0), time(0)),),
    )


def test_quality_report_exposes_dimensions_and_non_pit_state() -> None:
    report = market_data_quality_report(bars(), calendar=full_day_calendar())
    assert report["status"] == "review"
    assert report["dimensions"]["timestamp_integrity"]["status"] == "pass"
    assert report["dimensions"]["ohlcv_validity"]["status"] == "pass"
    assert report["dimensions"]["session_completeness"]["score"] == 100.0
    assert report["dimensions"]["availability_provenance"]["status"] == "not_point_in_time_ready"
    assert report["score_coverage_pct"] == 100.0


def test_quality_report_blocks_duplicate_and_invalid_ohlcv_rows() -> None:
    frame = bars()
    frame.loc[2, "date"] = frame.loc[1, "date"]
    frame.loc[2, "high"] = 1.0
    report = market_data_quality_report(frame, calendar=full_day_calendar())
    assert report["status"] == "blocked"
    assert report["dimensions"]["timestamp_integrity"]["duplicate_timestamp_rows"] == 1
    assert report["dimensions"]["ohlcv_validity"]["invalid_rows"] == 1


def test_quality_report_keeps_unknown_session_dimensions_out_of_score() -> None:
    report = market_data_quality_report(bars())
    assert report["dimensions"]["session_completeness"]["status"] == "unknown"
    assert report["dimensions"]["session_conformity"]["status"] == "unknown"
    assert report["score_coverage_pct"] == 65.0


def test_quality_policy_can_allow_negative_contract_prices() -> None:
    frame = bars()
    frame.loc[0, ["open", "high", "low", "close"]] = [-1.0, -0.5, -2.0, -1.5]
    report = market_data_quality_report(
        frame,
        calendar=full_day_calendar(),
        policy=MarketDataQualityPolicy(allow_negative_prices=True),
    )
    assert report["dimensions"]["ohlcv_validity"]["status"] == "pass"


def test_quality_policy_rejects_invalid_outside_session_fraction() -> None:
    with pytest.raises(ValueError, match="maximum_outside_session_fraction"):
        MarketDataQualityPolicy(maximum_outside_session_fraction=1.1)



def test_quality_report_preserves_precomputed_session_details() -> None:
    details = {
        "observed_bars_inside_configured_sessions": 2,
        "expected_missing_m1_bars_scanned": 1,
        "scan_truncated_episodes": 0,
        "observed_unique_timestamps": 3,
        "observed_bars_outside_configured_sessions": 1,
    }
    report = market_data_quality_report(
        bars(),
        calendar=full_day_calendar(),
        session_details=details,
    )
    assert report["session_details"] == details
    assert report["dimensions"]["session_completeness"]["score"] == pytest.approx(66.6667)
    assert report["dimensions"]["session_conformity"]["observed_bars_outside_sessions"] == 1
