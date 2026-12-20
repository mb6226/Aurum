"""Market-data quality scoring with explicit unknown and non-PIT states."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from aurum.quantitative.availability import availability_quality_summary
from aurum.quantitative.sessions import MarketSessionCalendar, session_gap_summary


@dataclass(frozen=True)
class MarketDataQualityPolicy:
    """Instrument-specific validation policy; do not assume all markets have positive prices."""

    allow_negative_prices: bool = False
    allow_zero_prices: bool = False
    maximum_outside_session_fraction: float = 0.0

    def __post_init__(self) -> None:
        if not 0.0 <= self.maximum_outside_session_fraction <= 1.0:
            raise ValueError("maximum_outside_session_fraction must be between zero and one")


def _dimension(status: str, score: float | None, **metrics: Any) -> dict[str, Any]:
    return {"status": status, "score": round(score, 4) if score is not None else None, **metrics}


def market_data_quality_report(
    frame: pd.DataFrame,
    *,
    calendar: MarketSessionCalendar | None = None,
    policy: MarketDataQualityPolicy | None = None,
    source_invalid_timestamp_rows: int = 0,
    source_out_of_order_pairs: int = 0,
    session_details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build auditable quality dimensions without imputing or silently deleting observations."""
    policy = policy or MarketDataQualityPolicy()
    if source_invalid_timestamp_rows < 0 or source_out_of_order_pairs < 0:
        raise ValueError("source timestamp defect counts cannot be negative")
    required = ("open", "high", "low", "close", "volume")
    missing_columns = sorted(set(required) - set(frame.columns))
    if "date" not in frame.columns:
        raise ValueError("Market quality report requires a normalized date column")

    timestamps = pd.to_datetime(frame["date"], utc=True, errors="coerce")
    valid_timestamps = timestamps.dropna()
    duplicate_rows = int(valid_timestamps.duplicated().sum())
    invalid_timestamp_rows = int(timestamps.isna().sum()) + source_invalid_timestamp_rows
    raw_diffs = valid_timestamps.diff().dropna()
    out_of_order_pairs = int((raw_diffs < pd.Timedelta(0)).sum()) + source_out_of_order_pairs
    timestamp_defects = invalid_timestamp_rows + duplicate_rows + out_of_order_pairs
    source_rows = len(frame) + source_invalid_timestamp_rows
    timestamp_score = max(0.0, 100.0 * (1.0 - timestamp_defects / max(source_rows, 1)))
    timestamp_dimension = _dimension(
        "pass" if timestamp_defects == 0 else "fail",
        timestamp_score,
        rows=source_rows,
        invalid_timestamp_rows=invalid_timestamp_rows,
        duplicate_timestamp_rows=duplicate_rows,
        out_of_order_pairs=out_of_order_pairs,
    )

    ohlcv_dimension: dict[str, Any]
    if missing_columns:
        ohlcv_dimension = _dimension(
            "unknown", None, missing_columns=missing_columns, invalid_rows=None
        )
    else:
        numeric = {
            column: pd.to_numeric(frame[column], errors="coerce").to_numpy(dtype=float)
            for column in required
        }
        finite = np.ones(len(frame), dtype=bool)
        for values in numeric.values():
            finite &= np.isfinite(values)
        invalid_bounds = (
            (numeric["high"] < numeric["open"])
            | (numeric["high"] < numeric["close"])
            | (numeric["high"] < numeric["low"])
            | (numeric["low"] > numeric["open"])
            | (numeric["low"] > numeric["close"])
        )
        negative_volume = numeric["volume"] < 0
        nonpositive_prices = np.zeros(len(frame), dtype=bool)
        if not policy.allow_negative_prices:
            nonpositive_prices |= numeric["open"] < 0
            nonpositive_prices |= numeric["high"] < 0
            nonpositive_prices |= numeric["low"] < 0
            nonpositive_prices |= numeric["close"] < 0
        if not policy.allow_zero_prices:
            nonpositive_prices |= (
                (numeric["open"] == 0)
                | (numeric["high"] == 0)
                | (numeric["low"] == 0)
                | (numeric["close"] == 0)
            )
        invalid = (~finite) | invalid_bounds | negative_volume | nonpositive_prices
        invalid_count = int(invalid.sum())
        ohlcv_dimension = _dimension(
            "pass" if invalid_count == 0 else "fail",
            max(0.0, 100.0 * (1.0 - invalid_count / max(len(frame), 1))),
            missing_columns=[],
            invalid_rows=invalid_count,
            non_finite_rows=int((~finite).sum()),
            invalid_ohlc_bounds=int(invalid_bounds.sum()),
            negative_volume_rows=int(negative_volume.sum()),
            price_policy_violations=int(nonpositive_prices.sum()),
            allow_negative_prices=policy.allow_negative_prices,
            allow_zero_prices=policy.allow_zero_prices,
        )

    resolved_session_details = session_details
    if calendar is None:
        completeness = _dimension("unknown", None, reason="session_calendar_unconfigured")
        session_conformity = _dimension("unknown", None, reason="session_calendar_unconfigured")
    else:
        resolved_session_details = resolved_session_details or session_gap_summary(frame, calendar)
        observed_inside = int(resolved_session_details["observed_bars_inside_configured_sessions"])
        expected_missing = int(resolved_session_details["expected_missing_m1_bars_scanned"])
        denominator = observed_inside + expected_missing
        completeness_score = 100.0 * observed_inside / denominator if denominator else 100.0
        completeness_status = (
            "pass"
            if expected_missing == 0 and not resolved_session_details["scan_truncated_episodes"]
            else "review"
        )
        completeness = _dimension(
            completeness_status,
            completeness_score,
            observed_bars_inside_sessions=observed_inside,
            expected_missing_bars_scanned=expected_missing,
            scan_truncated_episodes=resolved_session_details["scan_truncated_episodes"],
        )
        observed_total = int(resolved_session_details["observed_unique_timestamps"])
        outside = int(resolved_session_details["observed_bars_outside_configured_sessions"])
        outside_fraction = outside / observed_total if observed_total else 0.0
        session_score = 100.0 * (1.0 - outside_fraction)
        session_conformity = _dimension(
            "pass" if outside_fraction <= policy.maximum_outside_session_fraction else "review",
            session_score,
            observed_bars_outside_sessions=outside,
            observed_unique_timestamps=observed_total,
            outside_session_fraction=outside_fraction,
            permitted_fraction=policy.maximum_outside_session_fraction,
        )

    availability: dict[str, Any]
    if {"availability_basis", "pit_eligible"}.issubset(frame.columns):
        availability_summary = availability_quality_summary(frame)
        pit_rows = int(availability_summary["pit_eligible_rows"])
        total = int(availability_summary["rows"])
        ratio = pit_rows / total if total else 0.0
        availability = _dimension(
            "pass" if total > 0 and pit_rows == total else "not_point_in_time_ready",
            ratio * 100.0,
            **availability_summary,
        )
    else:
        availability = _dimension("unknown", None, reason="availability_provenance_missing")

    dimensions = {
        "timestamp_integrity": timestamp_dimension,
        "ohlcv_validity": ohlcv_dimension,
        "session_completeness": completeness,
        "session_conformity": session_conformity,
        "availability_provenance": availability,
    }
    weights = {
        "timestamp_integrity": 25.0,
        "ohlcv_validity": 25.0,
        "session_completeness": 20.0,
        "session_conformity": 15.0,
        "availability_provenance": 15.0,
    }
    known = [
        (weights[name], item["score"])
        for name, item in dimensions.items()
        if item["score"] is not None
    ]
    known_weight = sum(weight for weight, _ in known)
    readiness_score = (
        sum(weight * float(score) for weight, score in known) / known_weight
        if known_weight
        else None
    )
    hard_fail = timestamp_dimension["status"] == "fail" or ohlcv_dimension["status"] == "fail"
    fully_ready = all(item["status"] == "pass" for item in dimensions.values())
    if hard_fail:
        status = "blocked"
    elif fully_ready and readiness_score >= 95:
        status = "ready"
    else:
        status = "review"

    return {
        "status": status,
        "research_readiness_score": (
            round(readiness_score, 2) if readiness_score is not None else None
        ),
        "score_coverage_pct": round(known_weight, 2),
        "dimensions": dimensions,
        "session_details": resolved_session_details,
        "policy": {
            "allow_negative_prices": policy.allow_negative_prices,
            "allow_zero_prices": policy.allow_zero_prices,
            "maximum_outside_session_fraction": policy.maximum_outside_session_fraction,
        },
        "interpretation": " ".join(
            [
                "A readiness score summarizes configured checks; it does not certify "
                "source accuracy.",
                "Unknown dimensions are excluded from the weighted score "
                "and disclosed through coverage.",
                "Non-PIT data is not eligible for strict point-in-time research.",
            ]
        ),
    }
