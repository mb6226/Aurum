"""Append-only point-in-time history for source-provided market-bar revisions."""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

OHLCV_FIELDS = ("open", "high", "low", "close", "volume")
ACTIONS = frozenset(("upsert", "cancel"))


def _utc_iso(value: str | datetime, field: str) -> str:
    parsed = pd.Timestamp(value)
    if parsed.tzinfo is None:
        raise ValueError(f"{field} must be timezone-aware")
    return parsed.tz_convert("UTC").isoformat()


@dataclass(frozen=True)
class MarketBarRevision:
    revision_id: str
    source_id: str
    instrument_id: str
    symbol: str
    observed_at: str | datetime
    available_at: str | datetime
    ingested_at: str | datetime
    revision_number: int
    action: str = "upsert"
    open: float | None = None
    high: float | None = None
    low: float | None = None
    close: float | None = None
    volume: float | None = None

    def normalized(self) -> dict[str, Any]:
        if not all(
            value.strip()
            for value in (self.revision_id, self.source_id, self.instrument_id, self.symbol)
        ):
            raise ValueError("Revision, source, instrument, and symbol IDs are required")
        if self.revision_number < 0:
            raise ValueError("revision_number must be non-negative")
        if self.action not in ACTIONS:
            raise ValueError(f"action must be one of {sorted(ACTIONS)}")

        observed_at = _utc_iso(self.observed_at, "observed_at")
        available_at = _utc_iso(self.available_at, "available_at")
        ingested_at = _utc_iso(self.ingested_at, "ingested_at")
        if available_at < observed_at:
            raise ValueError("available_at cannot precede observed_at")
        if ingested_at < available_at:
            raise ValueError("ingested_at cannot precede available_at")

        values: dict[str, float | None] = {}
        if self.action == "upsert":
            for field in OHLCV_FIELDS:
                raw = getattr(self, field)
                if raw is None or not math.isfinite(float(raw)):
                    raise ValueError(f"{field} must be a finite number for an upsert")
                values[field] = float(raw)
            if values["high"] < max(values["open"], values["close"], values["low"]):
                raise ValueError("high must be at least open, close, and low")
            if values["low"] > min(values["open"], values["close"], values["high"]):
                raise ValueError("low must be at most open, close, and high")
            if values["volume"] < 0:
                raise ValueError("volume must be non-negative")
        else:
            if any(getattr(self, field) is not None for field in OHLCV_FIELDS):
                raise ValueError("cancel revisions must not carry OHLCV values")
            values = {field: None for field in OHLCV_FIELDS}

        return {
            "revision_id": self.revision_id.strip(),
            "source_id": self.source_id.strip(),
            "instrument_id": self.instrument_id.strip(),
            "symbol": self.symbol.strip().upper(),
            "observed_at": observed_at,
            "available_at": available_at,
            "ingested_at": ingested_at,
            "revision_number": int(self.revision_number),
            "action": self.action,
            **values,
        }


class MarketDataRevisionStore:
    """SQLite ledger retaining every source revision; no update/delete API exists."""

    def __init__(self, database_path: str | Path) -> None:
        self.database_path = Path(database_path)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS market_bar_revisions (
                    revision_id TEXT PRIMARY KEY,
                    source_id TEXT NOT NULL,
                    instrument_id TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    observed_at TEXT NOT NULL,
                    available_at TEXT NOT NULL,
                    ingested_at TEXT NOT NULL,
                    revision_number INTEGER NOT NULL CHECK (revision_number >= 0),
                    action TEXT NOT NULL CHECK (action IN ('upsert', 'cancel')),
                    open REAL,
                    high REAL,
                    low REAL,
                    close REAL,
                    volume REAL,
                    payload_hash TEXT NOT NULL,
                    UNIQUE(source_id, instrument_id, observed_at, revision_number)
                );
                CREATE INDEX IF NOT EXISTS idx_bar_revision_asof
                    ON market_bar_revisions(source_id, instrument_id, observed_at, available_at);
                CREATE TRIGGER IF NOT EXISTS prevent_market_bar_revision_update
                BEFORE UPDATE ON market_bar_revisions
                BEGIN
                    SELECT RAISE(ABORT, 'market bar revision ledger is append-only');
                END;
                CREATE TRIGGER IF NOT EXISTS prevent_market_bar_revision_delete
                BEFORE DELETE ON market_bar_revisions
                BEGIN
                    SELECT RAISE(ABORT, 'market bar revision ledger is append-only');
                END;
                """
            )

    def append(self, revision: MarketBarRevision) -> bool:
        """Append a revision. Exact replay is idempotent; conflicting replay fails."""
        row = revision.normalized()
        payload_hash = hashlib.sha256(
            json.dumps(row, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        names = (
            "revision_id, source_id, instrument_id, symbol, observed_at, available_at, "
            "ingested_at, revision_number, action, open, high, low, close, volume, payload_hash"
        )
        keys = (
            "revision_id",
            "source_id",
            "instrument_id",
            "symbol",
            "observed_at",
            "available_at",
            "ingested_at",
            "revision_number",
            "action",
            "open",
            "high",
            "low",
            "close",
            "volume",
        )
        values = tuple(row[key] for key in keys) + (payload_hash,)
        placeholders = ",".join("?" for _ in values)
        with self._connect() as connection:
            existing = connection.execute(
                "SELECT payload_hash FROM market_bar_revisions WHERE revision_id = ?",
                (row["revision_id"],),
            ).fetchone()
            if existing is not None:
                if existing["payload_hash"] == payload_hash:
                    return False
                raise ValueError("revision_id already exists with different content")
            try:
                connection.execute(
                    f"INSERT INTO market_bar_revisions ({names}) VALUES ({placeholders})",
                    values,
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError("Conflicting source revision number or identity") from exc
        return True

    def history(
        self, *, source_id: str, instrument_id: str, observed_at: str | datetime
    ) -> pd.DataFrame:
        timestamp = _utc_iso(observed_at, "observed_at")
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM market_bar_revisions
                WHERE source_id = ? AND instrument_id = ? AND observed_at = ?
                ORDER BY available_at, revision_number, revision_id
                """,
                (source_id, instrument_id, timestamp),
            ).fetchall()
        return pd.DataFrame([dict(row) for row in rows])

    def select_as_of(
        self,
        as_of: str | datetime,
        *,
        source_id: str | None = None,
        mode: str = "latest_known",
        include_cancelled: bool = False,
    ) -> pd.DataFrame:
        """Resolve each source/instrument/bar to its first or latest known version."""
        cutoff = _utc_iso(as_of, "as_of")
        if mode not in {"first_known", "latest_known"}:
            raise ValueError("mode must be 'first_known' or 'latest_known'")
        query = "SELECT * FROM market_bar_revisions WHERE available_at <= ?"
        parameters: list[Any] = [cutoff]
        if source_id is not None:
            query += " AND source_id = ?"
            parameters.append(source_id)
        query += (
            " ORDER BY source_id, instrument_id, observed_at, "
            "available_at, revision_number, revision_id"
        )
        with self._connect() as connection:
            rows = [dict(row) for row in connection.execute(query, parameters).fetchall()]

        selected: dict[tuple[str, str, str], dict[str, Any]] = {}
        for row in rows:
            key = (row["source_id"], row["instrument_id"], row["observed_at"])
            if mode == "first_known":
                selected.setdefault(key, row)
            else:
                selected[key] = row
        resolved = list(selected.values())
        if not include_cancelled:
            resolved = [row for row in resolved if row["action"] != "cancel"]
        resolved.sort(key=lambda row: (row["symbol"], row["observed_at"], row["source_id"]))
        return pd.DataFrame(resolved)

    def count(self) -> int:
        with self._connect() as connection:
            return int(
                connection.execute("SELECT COUNT(*) FROM market_bar_revisions").fetchone()[0]
            )
