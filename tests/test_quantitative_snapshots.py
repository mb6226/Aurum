"""Tests for immutable content-addressed dataset snapshots."""

import hashlib
import json

import pandas as pd
import pytest

from aurum.quantitative.snapshots import create_dataset_snapshot


def test_snapshot_is_content_addressed_and_idempotent(tmp_path) -> None:
    source = tmp_path / "market_data.parquet"
    pd.DataFrame({"symbol": ["DJ30", "XAUUSD"], "close": [100.0, 2000.0]}).to_parquet(
        source,
        index=False,
    )
    created_at = pd.Timestamp("2026-01-01T00:00:00Z").to_pydatetime()

    first = create_dataset_snapshot(
        source,
        tmp_path / "snapshots",
        row_count=2,
        symbols=["xauusd", "dj30"],
        columns=["symbol", "close"],
        created_at=created_at,
    )
    second = create_dataset_snapshot(
        source,
        tmp_path / "snapshots",
        row_count=999,
        symbols=["OTHER"],
        columns=["different"],
    )

    expected_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    assert first["snapshot_id"] == f"sha256:{expected_hash}"
    assert first == second
    snapshot_dir = tmp_path / "snapshots" / expected_hash
    assert (snapshot_dir / "market_data.parquet").read_bytes() == source.read_bytes()
    assert json.loads((snapshot_dir / "manifest.json").read_text()) == first
    assert first["symbols"] == ["DJ30", "XAUUSD"]


def test_snapshot_detects_corrupted_existing_copy(tmp_path) -> None:
    source = tmp_path / "market_data.parquet"
    pd.DataFrame({"close": [1.0, 2.0]}).to_parquet(source, index=False)
    manifest = create_dataset_snapshot(
        source,
        tmp_path / "snapshots",
        row_count=2,
        symbols=["EURUSD"],
        columns=["close"],
    )
    digest = manifest["snapshot_id"].split(":", maxsplit=1)[1]
    snapshot_data = tmp_path / "snapshots" / digest / "market_data.parquet"
    snapshot_data.write_bytes(b"corrupted")

    with pytest.raises(ValueError, match="SHA-256"):
        create_dataset_snapshot(
            source,
            tmp_path / "snapshots",
            row_count=2,
            symbols=["EURUSD"],
            columns=["close"],
        )


def test_snapshot_requires_timezone_aware_creation_time(tmp_path) -> None:
    source = tmp_path / "market_data.parquet"
    pd.DataFrame({"close": [1.0]}).to_parquet(source, index=False)

    with pytest.raises(ValueError, match="timezone-aware"):
        create_dataset_snapshot(
            source,
            tmp_path / "snapshots",
            row_count=1,
            symbols=["WTI"],
            columns=["close"],
            created_at=pd.Timestamp("2026-01-01").to_pydatetime(),
        )
