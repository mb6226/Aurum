"""Deterministic snapshot-to-snapshot reconciliation for normalized OHLCV data."""

from __future__ import annotations

from collections import Counter
from datetime import UTC
from typing import Any

import numpy as np
import pandas as pd

OHLCV_FIELDS = ("open", "high", "low", "close", "volume")
PRICE_FIELDS = frozenset(("open", "high", "low", "close"))


def _index_rows(frame: pd.DataFrame) -> tuple[dict[tuple[str, str], tuple[Any, ...]], Counter, int]:
    required = {"symbol", "date", *OHLCV_FIELDS}
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"Reconciliation input is missing columns: {', '.join(missing)}")

    timestamps = pd.to_datetime(frame["date"], utc=True, errors="coerce")
    symbols = frame["symbol"].astype("string")
    invalid_key_rows = int((timestamps.isna() | symbols.isna()).sum())
    keys: list[tuple[str, str] | None] = []
    for symbol, timestamp in zip(symbols, timestamps, strict=True):
        if pd.isna(symbol) or pd.isna(timestamp):
            keys.append(None)
        else:
            keys.append((str(symbol).upper(), timestamp.tz_convert(UTC).isoformat()))

    counts: Counter = Counter(key for key in keys if key is not None)
    duplicate_keys = Counter({key: count for key, count in counts.items() if count > 1})
    indexed: dict[tuple[str, str], tuple[Any, ...]] = {}
    values = frame.loc[:, OHLCV_FIELDS].itertuples(index=False, name=None)
    for key, row_values in zip(keys, values, strict=True):
        if key is not None and counts[key] == 1:
            indexed[key] = row_values
    return indexed, duplicate_keys, invalid_key_rows


def _numeric_value(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if np.isfinite(number) else None


def reconcile_market_data(
    left: pd.DataFrame,
    right: pd.DataFrame,
    *,
    left_snapshot_id: str,
    right_snapshot_id: str,
    price_absolute_tolerance: float = 0.0,
    price_relative_tolerance: float = 0.0,
    volume_absolute_tolerance: float = 0.0,
    volume_relative_tolerance: float = 0.0,
) -> dict[str, Any]:
    """Compare two normalized snapshots without mutating or silently repairing either.

    Duplicate keys are ambiguous and excluded from value comparisons. Missing or
    non-finite OHLCV values are reported as exceptions, not imputed. Tolerances
    are explicit and field-specific; all timestamps are compared in UTC.
    """
    if not left_snapshot_id.strip() or not right_snapshot_id.strip():
        raise ValueError("Both snapshot IDs are required")
    tolerances = (
        price_absolute_tolerance,
        price_relative_tolerance,
        volume_absolute_tolerance,
        volume_relative_tolerance,
    )
    if any(not np.isfinite(value) or value < 0 for value in tolerances):
        raise ValueError("Reconciliation tolerances must be finite and non-negative")
    if left_snapshot_id == right_snapshot_id:
        raise ValueError("Snapshot IDs must be different")

    left_rows, left_duplicates, left_invalid = _index_rows(left)
    right_rows, right_duplicates, right_invalid = _index_rows(right)
    ambiguous_keys = set(left_duplicates) | set(right_duplicates)
    left_keys = set(left_rows)
    right_keys = set(right_rows)
    common_keys = sorted((left_keys & right_keys) - ambiguous_keys)
    left_only = sorted(left_keys - right_keys - ambiguous_keys)
    right_only = sorted(right_keys - left_keys - ambiguous_keys)

    exceptions: list[dict[str, Any]] = []
    for key in sorted(left_duplicates):
        exceptions.append(
            {
                "symbol": key[0],
                "timestamp": key[1],
                "category": "duplicate_key_left",
                "duplicate_rows": int(left_duplicates[key]),
            }
        )
    for key in sorted(right_duplicates):
        exceptions.append(
            {
                "symbol": key[0],
                "timestamp": key[1],
                "category": "duplicate_key_right",
                "duplicate_rows": int(right_duplicates[key]),
            }
        )
    for key in left_only:
        exceptions.append({"symbol": key[0], "timestamp": key[1], "category": "missing_on_right"})
    for key in right_only:
        exceptions.append({"symbol": key[0], "timestamp": key[1], "category": "missing_on_left"})

    exact_matches = 0
    within_tolerance_rows = 0
    mismatch_rows = 0
    field_mismatch_counts: Counter = Counter()
    for key in common_keys:
        left_row = left_rows[key]
        right_row = right_rows[key]
        differences: list[dict[str, Any]] = []
        outside_tolerance = False
        for field_index, field in enumerate(OHLCV_FIELDS):
            left_value = _numeric_value(left_row[field_index])
            right_value = _numeric_value(right_row[field_index])
            if left_value is None or right_value is None:
                differences.append(
                    {
                        "field": field,
                        "left": left_value,
                        "right": right_value,
                        "category": "missing_or_non_finite_value",
                    }
                )
                field_mismatch_counts[field] += 1
                outside_tolerance = True
                continue
            absolute_difference = abs(left_value - right_value)
            if field in PRICE_FIELDS:
                absolute_tolerance = price_absolute_tolerance
                relative_tolerance = price_relative_tolerance
            else:
                absolute_tolerance = volume_absolute_tolerance
                relative_tolerance = volume_relative_tolerance
            allowed_difference = absolute_tolerance + relative_tolerance * max(
                abs(left_value), abs(right_value)
            )
            if absolute_difference > allowed_difference:
                differences.append(
                    {
                        "field": field,
                        "left": left_value,
                        "right": right_value,
                        "absolute_difference": absolute_difference,
                        "allowed_difference": allowed_difference,
                        "category": "outside_tolerance",
                    }
                )
                field_mismatch_counts[field] += 1
                outside_tolerance = True
            elif absolute_difference > 0:
                differences.append(
                    {
                        "field": field,
                        "left": left_value,
                        "right": right_value,
                        "absolute_difference": absolute_difference,
                        "allowed_difference": allowed_difference,
                        "category": "within_tolerance",
                    }
                )
        if not differences:
            exact_matches += 1
        elif outside_tolerance:
            mismatch_rows += 1
            exceptions.append(
                {
                    "symbol": key[0],
                    "timestamp": key[1],
                    "category": "value_mismatch",
                    "field_differences": differences,
                }
            )
        else:
            within_tolerance_rows += 1

    exceptions.sort(key=lambda item: (item["timestamp"], item["symbol"], item["category"]))
    return {
        "left_snapshot_id": left_snapshot_id,
        "right_snapshot_id": right_snapshot_id,
        "comparison_method": "symbol_utc_timestamp_exact_key_with_explicit_numeric_tolerances",
        "summary": {
            "left_rows": int(len(left)),
            "right_rows": int(len(right)),
            "left_invalid_key_rows": left_invalid,
            "right_invalid_key_rows": right_invalid,
            "left_duplicate_keys": len(left_duplicates),
            "right_duplicate_keys": len(right_duplicates),
            "ambiguous_duplicate_keys": len(ambiguous_keys),
            "matched_unique_keys": len(common_keys),
            "exact_match_rows": exact_matches,
            "within_tolerance_rows": within_tolerance_rows,
            "mismatch_rows": mismatch_rows,
            "missing_on_right": len(left_only),
            "missing_on_left": len(right_only),
            "field_mismatch_counts": dict(sorted(field_mismatch_counts.items())),
            "exception_count": len(exceptions),
        },
        "tolerances": {
            "price_absolute": price_absolute_tolerance,
            "price_relative": price_relative_tolerance,
            "volume_absolute": volume_absolute_tolerance,
            "volume_relative": volume_relative_tolerance,
        },
        "exceptions": exceptions,
        "interpretation": (
            "A difference identifies disagreement between these snapshots, not which source is "
            "correct. Duplicate keys are excluded from value comparison. No rows are repaired, "
            "imputed, or deleted. Timestamp bucketing, instrument definitions, adjustments, "
            "sessions, and vendor correction policies must be checked before attributing a cause."
        ),
    }
