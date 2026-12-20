from datetime import date, time

import pandas as pd
import pytest

from aurum.quantitative.sessions import MarketSessionCalendar, SessionWindow, session_gap_summary


def weekday_calendar() -> MarketSessionCalendar:
    return MarketSessionCalendar(
        symbol="TEST",
        timezone_name="America/New_York",
        sessions=(SessionWindow(time(9, 30), time(16), frozenset({0, 1, 2, 3, 4})),),
        holidays=frozenset({date(2026, 1, 19)}),
    )


def test_session_membership_respects_timezone_and_weekday_schedule() -> None:
    calendar = weekday_calendar()
    assert calendar.is_open(pd.Timestamp("2026-01-05T14:30:00Z"))
    assert not calendar.is_open(pd.Timestamp("2026-01-05T21:00:00Z"))
    assert not calendar.is_open(pd.Timestamp("2026-01-10T15:00:00Z"))


def test_session_membership_uses_dst_aware_iana_timezone() -> None:
    calendar = weekday_calendar()
    assert calendar.is_open(pd.Timestamp("2026-01-05T14:30:00Z"))
    assert calendar.is_open(pd.Timestamp("2026-07-06T13:30:00Z"))


def test_holidays_and_date_overrides_are_respected() -> None:
    calendar = MarketSessionCalendar(
        symbol="TEST",
        timezone_name="UTC",
        sessions=(SessionWindow(time(9), time(17), frozenset(range(5))),),
        holidays=frozenset({date(2026, 1, 19)}),
        date_overrides={date(2026, 1, 20): (SessionWindow(time(9), time(12)),)},
    )
    assert not calendar.is_open(pd.Timestamp("2026-01-19T10:00:00Z"))
    assert calendar.is_open(pd.Timestamp("2026-01-20T11:00:00Z"))
    assert not calendar.is_open(pd.Timestamp("2026-01-20T13:00:00Z"))


def test_overnight_session_is_anchored_to_opening_weekday() -> None:
    calendar = MarketSessionCalendar(
        symbol="FX",
        timezone_name="UTC",
        sessions=(SessionWindow(time(22), time(2), frozenset({0})),),
    )
    assert calendar.is_open(pd.Timestamp("2026-01-05T23:00:00Z"))
    assert calendar.is_open(pd.Timestamp("2026-01-06T01:00:00Z"))
    assert not calendar.is_open(pd.Timestamp("2026-01-06T03:00:00Z"))


def test_gap_summary_distinguishes_session_closure_from_missing_bars() -> None:
    calendar = MarketSessionCalendar(
        symbol="TEST",
        timezone_name="UTC",
        sessions=(SessionWindow(time(9), time(9, 4), frozenset({0})),),
    )
    frame = pd.DataFrame(
        {
            "date": pd.to_datetime(
                [
                    "2026-01-05T08:59:00Z",
                    "2026-01-05T09:00:00Z",
                    "2026-01-05T09:03:00Z",
                    "2026-01-05T09:04:00Z",
                    "2026-01-06T09:00:00Z",
                ],
                utc=True,
            )
        }
    )
    result = session_gap_summary(frame, calendar)
    assert result["expected_missing_m1_bars_scanned"] == 2
    assert result["closed_session_minutes_scanned"] > 0
    assert result["gap_episodes"] == 2


def test_gap_summary_bounds_large_gap_scans() -> None:
    calendar = MarketSessionCalendar(
        symbol="CRYPTO", timezone_name="UTC", sessions=(SessionWindow(time(0), time(0)),)
    )
    frame = pd.DataFrame(
        {"date": pd.to_datetime(["2026-01-01T00:00:00Z", "2026-02-01T00:00:00Z"], utc=True)}
    )
    result = session_gap_summary(frame, calendar, max_minutes_per_gap=60)
    assert result["scan_truncated_episodes"] == 1
    assert result["expected_missing_m1_bars_scanned"] == 60


def test_session_calendar_rejects_naive_timestamps_and_bad_timezone() -> None:
    calendar = weekday_calendar()
    with pytest.raises(ValueError, match="timezone-aware"):
        calendar.is_open(pd.Timestamp("2026-01-05 14:30"))
    with pytest.raises(ValueError, match="Unknown IANA timezone"):
        MarketSessionCalendar(
            symbol="TEST", timezone_name="Not/A_Real_Zone",
            sessions=(SessionWindow(time(9), time(17)),),
        )


def test_from_mapping_builds_auditable_calendar() -> None:
    calendar = MarketSessionCalendar.from_mapping(
        "eurusd",
        {
            "timezone": "UTC",
            "sessions": [{"open": "07:00", "close": "17:00", "weekdays": [0, 1, 2, 3, 4]}],
            "holidays": ["2026-01-01"],
            "date_overrides": {"2026-12-24": [{"open": "07:00", "close": "12:00"}]},
        },
    )
    assert calendar.symbol == "EURUSD"
    assert calendar.is_open(pd.Timestamp("2026-01-05T08:00:00Z"))
    assert not calendar.is_open(pd.Timestamp("2026-01-01T08:00:00Z"))



def test_date_override_weekday_filter_is_enforced() -> None:
    calendar = MarketSessionCalendar(
        symbol="TEST",
        timezone_name="UTC",
        sessions=(SessionWindow(time(9), time(17)),),
        date_overrides={
            date(2026, 1, 20): (SessionWindow(time(9), time(12), frozenset({0})),)
        },
    )
    assert not calendar.is_open(pd.Timestamp("2026-01-20T10:00:00Z"))


def test_gap_summary_rejects_non_minute_aligned_bars() -> None:
    calendar = MarketSessionCalendar(
        symbol="TEST",
        timezone_name="UTC",
        sessions=(SessionWindow(time(9), time(17)),),
    )
    frame = pd.DataFrame(
        {"date": pd.to_datetime(["2026-01-05T09:00:01Z"], utc=True)}
    )
    with pytest.raises(ValueError, match="minute-aligned"):
        session_gap_summary(frame, calendar)
