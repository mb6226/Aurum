"""Content-addressed, immutable snapshots for quantitative research datasets."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def create_dataset_snapshot(
    dataset_path: str | Path,
    snapshots_dir: str | Path,
    *,
    row_count: int,
    symbols: list[str],
    columns: list[str],
    created_at: datetime | None = None,
) -> dict[str, Any]:
    """Store a content-addressed dataset copy and immutable JSON manifest.

    The snapshot ID is the SHA-256 digest of the exact source file bytes.
    Existing snapshots are verified and returned unchanged; corrupted or
    conflicting snapshot content raises instead of being silently replaced.
    """
    source = Path(dataset_path)
    if not source.is_file():
        raise FileNotFoundError(f"Dataset file does not exist: {source}")
    if row_count < 0:
        raise ValueError("row_count cannot be negative")

    digest = _sha256(source)
    snapshot_id = f"sha256:{digest}"
    snapshot_dir = Path(snapshots_dir) / digest
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    snapshot_data = snapshot_dir / source.name
    manifest_path = snapshot_dir / "manifest.json"

    if snapshot_data.exists():
        if _sha256(snapshot_data) != digest:
            raise ValueError(f"Existing snapshot data failed SHA-256 verification: {snapshot_id}")
    else:
        temporary_data = snapshot_dir / f".{source.name}.tmp"
        shutil.copyfile(source, temporary_data)
        if _sha256(temporary_data) != digest:
            temporary_data.unlink(missing_ok=True)
            raise ValueError("Dataset changed while snapshot was being copied")
        os.replace(temporary_data, snapshot_data)

    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("dataset_sha256") != digest:
            raise ValueError(f"Existing snapshot manifest conflicts with dataset: {snapshot_id}")
        return manifest

    timestamp = created_at or datetime.now(UTC)
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise ValueError("Snapshot created_at must be timezone-aware")
    manifest = {
        "snapshot_id": snapshot_id,
        "dataset_file": source.name,
        "dataset_sha256": digest,
        "dataset_size_bytes": source.stat().st_size,
        "row_count": row_count,
        "symbols": sorted(set(symbol.upper() for symbol in symbols)),
        "columns": list(columns),
        "created_at": timestamp.astimezone(UTC).isoformat(),
    }
    temporary_manifest = snapshot_dir / ".manifest.json.tmp"
    temporary_manifest.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(temporary_manifest, manifest_path)
    return manifest
