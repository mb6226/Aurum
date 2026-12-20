"""Canonical instrument reference data and effective-dated provider symbol mappings.

Symbols are source-scoped aliases, never globally unique instrument identities.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def _utc(value: str | datetime, field: str) -> str:
    parsed = (
        datetime.fromisoformat(value.replace("Z", "+00:00"))
        if isinstance(value, str)
        else value
    )
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field} must be timezone-aware")
    return parsed.astimezone(UTC).isoformat()


@dataclass(frozen=True)
class CanonicalInstrument:
    instrument_id: str
    display_symbol: str
    asset_class: str
    instrument_type: str
    base_currency: str | None = None
    quote_currency: str | None = None
    price_unit: str | None = None
    volume_unit: str | None = None
    venue: str | None = None
    contract_specification: str | None = None
    metadata: dict[str, Any] | None = None

    def normalized(self) -> dict[str, Any]:
        required = (
            self.instrument_id,
            self.display_symbol,
            self.asset_class,
            self.instrument_type,
        )
        if any(not value.strip() for value in required):
            raise ValueError("instrument identity and classification fields are required")
        return {
            **asdict(self),
            "instrument_id": self.instrument_id.strip(),
            "display_symbol": self.display_symbol.strip().upper(),
            "asset_class": self.asset_class.strip().lower(),
            "instrument_type": self.instrument_type.strip().lower(),
            "metadata": self.metadata or {},
        }


@dataclass(frozen=True)
class ProviderInstrumentMapping:
    mapping_id: str
    provider_id: str
    source_symbol: str
    instrument_id: str
    valid_from: str | datetime
    valid_to: str | datetime | None = None
    source_instrument_id: str | None = None
    evidence_ref: str | None = None
    approved_by: str | None = None

    def normalized(self) -> dict[str, Any]:
        required = (
            self.mapping_id,
            self.provider_id,
            self.source_symbol,
            self.instrument_id,
        )
        if any(not value.strip() for value in required):
            raise ValueError("mapping identity fields are required")
        start = _utc(self.valid_from, "valid_from")
        end = _utc(self.valid_to, "valid_to") if self.valid_to is not None else None
        if end is not None and end <= start:
            raise ValueError("valid_to must be later than valid_from")
        return {
            **asdict(self),
            "mapping_id": self.mapping_id.strip(),
            "provider_id": self.provider_id.strip().lower(),
            "source_symbol": self.source_symbol.strip(),
            "instrument_id": self.instrument_id.strip(),
            "valid_from": start,
            "valid_to": end,
        }


class InstrumentMaster:
    """SQLite reference master; ambiguous aliases fail closed and mappings are temporal."""

    def __init__(self, database_path: str | Path) -> None:
        self.database_path = Path(database_path)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.database_path) as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS instruments (
                    instrument_id TEXT PRIMARY KEY,
                    payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS provider_mappings (
                    mapping_id TEXT PRIMARY KEY,
                    provider_id TEXT NOT NULL,
                    source_symbol TEXT NOT NULL,
                    instrument_id TEXT NOT NULL REFERENCES instruments(instrument_id),
                    valid_from TEXT NOT NULL,
                    valid_to TEXT,
                    payload TEXT NOT NULL,
                    UNIQUE(provider_id, source_symbol, valid_from)
                );
                CREATE INDEX IF NOT EXISTS idx_provider_mapping_lookup
                ON provider_mappings(provider_id, source_symbol, valid_from, valid_to);
                """
            )

    def register_instrument(self, instrument: CanonicalInstrument) -> None:
        row = instrument.normalized()
        payload = json.dumps(row, sort_keys=True)
        with sqlite3.connect(self.database_path) as db:
            existing = db.execute(
                "SELECT payload FROM instruments WHERE instrument_id=?",
                (row["instrument_id"],),
            ).fetchone()
            if existing and existing[0] != payload:
                raise ValueError(
                    "canonical instrument ID already registered with different metadata"
                )
            db.execute(
                "INSERT OR IGNORE INTO instruments VALUES (?, ?)",
                (row["instrument_id"], payload),
            )

    def add_mapping(self, mapping: ProviderInstrumentMapping) -> None:
        row = mapping.normalized()
        with sqlite3.connect(self.database_path) as db:
            registered = db.execute(
                "SELECT 1 FROM instruments WHERE instrument_id=?",
                (row["instrument_id"],),
            ).fetchone()
            if not registered:
                raise ValueError("mapping references an unknown canonical instrument")
            overlaps = db.execute(
                """
                SELECT mapping_id
                FROM provider_mappings
                WHERE provider_id=? AND source_symbol=?
                  AND COALESCE(valid_to, '9999-12-31T23:59:59+00:00') > ?
                  AND (? IS NULL OR valid_from < ?)
                """,
                (
                    row["provider_id"],
                    row["source_symbol"],
                    row["valid_from"],
                    row["valid_to"],
                    row["valid_to"],
                ),
            ).fetchall()
            if overlaps:
                raise ValueError(
                    "provider symbol mapping overlaps an existing validity interval"
                )
            payload = json.dumps(row, sort_keys=True)
            try:
                db.execute(
                    """
                    INSERT INTO provider_mappings (
                        mapping_id, provider_id, source_symbol, instrument_id,
                        valid_from, valid_to, payload
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        row["mapping_id"],
                        row["provider_id"],
                        row["source_symbol"],
                        row["instrument_id"],
                        row["valid_from"],
                        row["valid_to"],
                        payload,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError("mapping identity already exists") from exc

    def resolve(
        self,
        provider_id: str,
        source_symbol: str,
        as_of: str | datetime,
    ) -> CanonicalInstrument:
        instant = _utc(as_of, "as_of")
        with sqlite3.connect(self.database_path) as db:
            rows = db.execute(
                """
                SELECT i.payload
                FROM provider_mappings m
                JOIN instruments i ON i.instrument_id=m.instrument_id
                WHERE m.provider_id=? AND m.source_symbol=? AND m.valid_from<=?
                  AND (m.valid_to IS NULL OR ?<m.valid_to)
                """,
                (
                    provider_id.strip().lower(),
                    source_symbol.strip(),
                    instant,
                    instant,
                ),
            ).fetchall()
        if not rows:
            raise LookupError("no provider mapping is valid at the requested time")
        if len(rows) != 1:
            raise ValueError("ambiguous provider symbol mapping")
        return CanonicalInstrument(**json.loads(rows[0][0]))

    def list_instruments(self) -> list[CanonicalInstrument]:
        with sqlite3.connect(self.database_path) as db:
            rows = db.execute(
                "SELECT payload FROM instruments ORDER BY instrument_id"
            ).fetchall()
        return [CanonicalInstrument(**json.loads(row[0])) for row in rows]
