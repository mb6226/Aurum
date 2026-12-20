"""Configurable, timezone-aware market-session and M1 gap classification."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pandas as pd


@dataclass(frozen=True)
class SessionWindow:
    """A local-time session; weekdays refer to the session's opening date."""

    open_time: time
    close_time: time
    weekdays: frozenset[int] = field(default_factory=lambda: frozenset(range(7)))

    def __post_init__(self) -> None:
        if not self.weekdays or any(day < 0 or day > 6 for day in self.weekdays):
            raise ValueError("Session weekdays must contain values from 0 (Mon) to 6 (Sun)")
        if self.open_time.second or self.open_time.microsecond:
            raise ValueError("Session boundaries must have minute precision")
        if self.close_time.second or self.close_time.microsecond:
            raise ValueError("Session boundaries must have minute precision")

    @classmethod
    def from_mapping(cls, value: dict) -> SessionWindow:
        return cls(
            open_time=time.fromisoformat(value["open"]),
            close_time=time.fromisoformat(value["close"]),
            weekdays=frozenset(int(day) for day in value.get("weekdays", range(7))),
        )


@dataclass(frozen=True)
class MarketSessionCalendar:
    """Explicit vendor/instrument session policy for bar-open timestamps."""

    symbol: str
    timezone_name: str
    sessions: tuple[SessionWindow, ...]
    holidays: frozenset[date] = frozenset()
    date_overrides: dict[date, tuple[SessionWindow, ...]] = field(default_factory=dict)
    timestamp_convention: str = "bar_open"

    def __post_init__(self) -> None:
        if not self.symbol.strip():
            raise ValueError("Calendar symbol cannot be empty")
        if not self.sessions:
            raise ValueError("At least one weekly session window is required")
        if self.timestamp_convention != "bar_open":
            raise ValueError("Only explicit bar_open timestamp convention is supported")
        try:
            ZoneInfo(self.timezone_name)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"Unknown IANA timezone: {self.timezone_name}") from exc

    @classmethod
    def from_mapping(cls, symbol: str, value: dict) -> MarketSessionCalendar:
        sessions = tuple(SessionWindow.from_mapping(item) for item in value["sessions"])
        overrides = {
            date.fromisoformat(day): tuple(SessionWindow.from_mapping(item) for item in windows)
            for day, windows in value.get("date_overrides", {}).items()
        }
        return cls(
            symbol=symbol.upper(),
            timezone_name=value["timezone"],
            sessions=sessions,
            holidays=frozenset(date.fromisoformat(day) for day in value.get("holidays", [])),
            date_overrides=overrides,
            timestamp_convention=value.get("timestamp_convention", "bar_open"),
        )

    def _windows_for(self, anchor_date: date) -> tuple[SessionWindow, ...]:
        if anchor_date in self.holidays:
            return ()
        if anchor_date in self.date_overrides:
            return tuple(
                window
                for window in self.date_overrides[anchor_date]
                if anchor_date.weekday() in window.weekdays
            )
        return tuple(window for window in self.sessions if anchor_date.weekday() in window.weekdays)

    def is_open(self, timestamp: datetime | pd.Timestamp) -> bool:
        """Return whether a UTC-aware bar-open timestamp is inside a configured session."""
        value = pd.Timestamp(timestamp)
        if value.tzinfo is None:
            raise ValueError("Session classification requires timezone-aware timestamps")
        if value.second or value.microsecond or value.nanosecond:
            raise ValueError("M1 session classification requires minute-aligned timestamps")
        local = value.to_pydatetime().astimezone(ZoneInfo(self.timezone_name))
        local_time = local.time().replace(tzinfo=None)
        current_date = local.date()

        for anchor_date in (current_date, current_date - timedelta(days=1)):
            for window in self._windows_for(anchor_date):
                start, end = window.open_time, window.close_time
                if start == end:
                    if anchor_date == current_date:
                        return True
                elif start < end:
                    if anchor_date == current_date and start <= local_time < end:
                        return True
                elif (anchor_date == current_date and local_time >= start) or (
                    anchor_date == current_date - timedelta(days=1) and local_time < end
                ):
                    return True
        return False


def session_gap_summary(
    frame: pd.DataFrame,
    calendar: MarketSessionCalendar,
    *,
    timestamp_column: str = "date",
    max_minutes_per_gap: int = 10_080,
    max_examples: int = 100,
) -> dict:
    """Separate expected missing M1 bars from closed-session intervals.

    Large intervals are bounded to one week per episode. Truncated intervals are
    explicitly counted so the result never presents a partial scan as complete.
    """
    if timestamp_column not in frame.columns:
        raise ValueError(f"Missing timestamp column: {timestamp_column}")
    if max_minutes_per_gap < 1:
        raise ValueError("max_minutes_per_gap must be positive")

    parsed = pd.to_datetime(frame[timestamp_column], utc=True, errors="coerce").dropna()
    timestamps = parsed.drop_duplicates().sort_values()
    outside_session = sum(not calendar.is_open(value) for value in timestamps)
    inside_session = len(timestamps) - outside_session
    expected_missing = 0
    closed_minutes = 0
    gap_episodes = 0
    truncated_episodes = 0
    examples: list[dict] = []

    for previous, current in zip(timestamps.iloc[:-1], timestamps.iloc[1:], strict=True):
        missing_minutes = int((current - previous).total_seconds() // 60) - 1
        if missing_minutes <= 0:
            continue
        gap_episodes += 1
        scanned = min(missing_minutes, max_minutes_per_gap)
        expected_in_gap = 0
        closed_in_gap = 0
        cursor = previous + pd.Timedelta(minutes=1)
        for _ in range(scanned):
            if calendar.is_open(cursor):
                expected_in_gap += 1
            else:
                closed_in_gap += 1
            cursor += pd.Timedelta(minutes=1)
        expected_missing += expected_in_gap
        closed_minutes += closed_in_gap
        truncated = scanned < missing_minutes
        if truncated:
            truncated_episodes += 1
        if len(examples) < max_examples:
            examples.append(
                {
                    "from": previous.isoformat(),
                    "to": current.isoformat(),
                    "missing_minutes": missing_minutes,
                    "scanned_minutes": scanned,
                    "expected_missing_bars": expected_in_gap,
                    "closed_session_minutes": closed_in_gap,
                    "scan_truncated": truncated,
                }
            )

    return {
        "status": "calendar_aware",
        "symbol": calendar.symbol,
        "timezone": calendar.timezone_name,
        "timestamp_convention": calendar.timestamp_convention,
        "observed_unique_timestamps": int(len(timestamps)),
        "observed_bars_inside_configured_sessions": int(inside_session),
        "observed_bars_outside_configured_sessions": int(outside_session),
        "gap_episodes": gap_episodes,
        "expected_missing_m1_bars_scanned": expected_missing,
        "closed_session_minutes_scanned": closed_minutes,
        "scan_truncated_episodes": truncated_episodes,
        "max_minutes_scanned_per_gap": max_minutes_per_gap,
        "gap_examples": examples,
        "interpretation": (
            "Expected missing bars are counted only inside explicitly configured sessions. "
            "Closed-session minutes are not treated as missing data. Large gaps may be "
            "partially scanned; inspect scan_truncated_episodes before using totals."
        ),
    }
