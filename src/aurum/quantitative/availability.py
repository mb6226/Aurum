"""Explicit availability metadata handling for historical market observations."""

from __future__ import annotations

from typing import Any

import pandas as pd


def annotate_point_in_time_availability(
    frame: pd.DataFrame,
    *,
    timestamp_column: str = "date",
    availability_column: str = "available_at",
    source_availability_semantics: str | None = None,
) -> pd.DataFrame:
    """Classify availability without inventing timestamps or latency assumptions."""
    data = frame.copy()
    if timestamp_column not in data.columns:
        raise ValueError(f"Missing observation timestamp column: {timestamp_column}")
    data[timestamp_column] = pd.to_datetime(
        data[timestamp_column], utc=True, errors="coerce"
    )
    if data[timestamp_column].isna().any():
        raise ValueError("Observation timestamps contain invalid values")

    semantics = (source_availability_semantics or "").strip()
    if availability_column not in data.columns:
        if semantics:
            raise ValueError(
                "Availability semantics were configured but the source availability "
                f"column '{availability_column}' is absent"
            )
        data[availability_column] = pd.NaT
        data["availability_basis"] = "unknown"
        data["pit_eligible"] = False
        return data

    data[availability_column] = pd.to_datetime(
        data[availability_column], utc=True, errors="coerce"
    )
    if data[availability_column].isna().any():
        raise ValueError("Source availability timestamps contain invalid values")
    if (data[availability_column] < data[timestamp_column]).any():
        raise ValueError("An observation cannot be available before its timestamp")

    if semantics:
        data["availability_basis"] = f"source_verified:{semantics}"
        data["pit_eligible"] = True
    else:
        data["availability_basis"] = "source_field_unverified"
        data["pit_eligible"] = False
    return data


def availability_quality_summary(frame: pd.DataFrame) -> dict[str, Any]:
    """Summarize availability provenance without treating unknown as usable."""
    if "availability_basis" not in frame or "pit_eligible" not in frame:
        raise ValueError("Frame has not been annotated with availability metadata")
    eligible = frame["pit_eligible"].fillna(False).astype(bool)
    counts = frame["availability_basis"].value_counts(dropna=False).to_dict()
    return {
        "rows": int(len(frame)),
        "pit_eligible_rows": int(eligible.sum()),
        "non_pit_rows": int((~eligible).sum()),
        "availability_basis_counts": {str(key): int(value) for key, value in counts.items()},
        "strict_pit_ready": bool(len(frame) > 0 and eligible.all()),
    }
