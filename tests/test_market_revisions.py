from datetime import UTC, datetime, timedelta

import pytest

from aurum.quantitative.revisions import MarketBarRevision, MarketDataRevisionStore


def revision(
    revision_id: str,
    revision_number: int,
    available_at: datetime,
    *,
    close: float = 1.15,
    action: str = "upsert",
) -> MarketBarRevision:
    values = (
        {}
        if action == "cancel"
        else {
            "open": 1.1,
            "high": max(1.2, close),
            "low": 1.0,
            "close": close,
            "volume": 10.0,
        }
    )
    return MarketBarRevision(
        revision_id=revision_id,
        source_id="vendor-a",
        instrument_id="EURUSD.SPOT",
        symbol="EURUSD",
        observed_at=datetime(2026, 1, 5, 9, 0, tzinfo=UTC),
        available_at=available_at,
        ingested_at=available_at + timedelta(seconds=1),
        revision_number=revision_number,
        action=action,
        **values,
    )


def test_revision_ledger_preserves_first_and_latest_known_values(tmp_path) -> None:
    store = MarketDataRevisionStore(tmp_path / "revisions.sqlite")
    first = datetime(2026, 1, 5, 9, 1, tzinfo=UTC)
    correction = datetime(2026, 1, 5, 9, 5, tzinfo=UTC)
    assert store.append(revision("v1", 1, first, close=1.15))
    assert store.append(revision("v2", 2, correction, close=1.16))

    before = store.select_as_of(first + timedelta(seconds=2), source_id="vendor-a")
    after = store.select_as_of(correction + timedelta(seconds=2), source_id="vendor-a")
    first_known = store.select_as_of(
        correction + timedelta(seconds=2), source_id="vendor-a", mode="first_known"
    )
    assert before.iloc[0]["close"] == pytest.approx(1.15)
    assert after.iloc[0]["close"] == pytest.approx(1.16)
    assert first_known.iloc[0]["close"] == pytest.approx(1.15)
    assert store.count() == 2


def test_revision_ledger_replay_is_idempotent_and_conflicts_are_rejected(tmp_path) -> None:
    store = MarketDataRevisionStore(tmp_path / "revisions.sqlite")
    when = datetime(2026, 1, 5, 9, 1, tzinfo=UTC)
    item = revision("v1", 1, when)
    assert store.append(item)
    assert not store.append(item)
    with pytest.raises(ValueError, match="different content"):
        store.append(revision("v1", 1, when, close=1.17))
    assert store.count() == 1


def test_revision_ledger_retains_cancellation_without_rewriting_history(tmp_path) -> None:
    store = MarketDataRevisionStore(tmp_path / "revisions.sqlite")
    first = datetime(2026, 1, 5, 9, 1, tzinfo=UTC)
    cancelled = datetime(2026, 1, 5, 9, 8, tzinfo=UTC)
    store.append(revision("v1", 1, first))
    store.append(revision("v2", 2, cancelled, action="cancel"))
    before = store.select_as_of(first + timedelta(seconds=2))
    after = store.select_as_of(cancelled + timedelta(seconds=2))
    audit = store.select_as_of(cancelled + timedelta(seconds=2), include_cancelled=True)
    assert len(before) == 1
    assert after.empty
    assert audit.iloc[0]["action"] == "cancel"
    assert (
        store.history(
            source_id="vendor-a",
            instrument_id="EURUSD.SPOT",
            observed_at=datetime(2026, 1, 5, 9, 0, tzinfo=UTC),
        ).shape[0]
        == 2
    )


def test_revision_ledger_rejects_naive_timestamps_and_bad_ohlcv(tmp_path) -> None:
    store = MarketDataRevisionStore(tmp_path / "revisions.sqlite")
    item = revision("v1", 1, datetime(2026, 1, 5, 9, 1, tzinfo=UTC))
    with pytest.raises(ValueError, match="timezone-aware"):
        store.append(MarketBarRevision(**{**item.__dict__, "observed_at": "2026-01-05T09:00:00"}))
    invalid = MarketBarRevision(
        **{
            **item.__dict__,
            "revision_id": "v2",
            "revision_number": 2,
            "available_at": datetime(2026, 1, 5, 9, 2, tzinfo=UTC),
            "ingested_at": datetime(2026, 1, 5, 9, 2, 1, tzinfo=UTC),
            "high": 1.0,
        }
    )
    with pytest.raises(ValueError, match="high"):
        store.append(invalid)


def test_revision_ledger_validates_revision_identity_and_asof_mode(tmp_path) -> None:
    store = MarketDataRevisionStore(tmp_path / "revisions.sqlite")
    when = datetime(2026, 1, 5, 9, 1, tzinfo=UTC)
    with pytest.raises(ValueError, match="mode"):
        store.select_as_of(when, mode="latest")
    with pytest.raises(ValueError, match="revision[_ ]number"):
        store.append(revision("v1", -1, when))


def test_revision_ledger_database_triggers_reject_mutation(tmp_path) -> None:
    import sqlite3

    store = MarketDataRevisionStore(tmp_path / "revisions.sqlite")
    store.append(revision("v1", 1, datetime(2026, 1, 5, 9, 1, tzinfo=UTC)))
    with sqlite3.connect(store.database_path) as connection:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            connection.execute("UPDATE market_bar_revisions SET close = 1.2")
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            connection.execute("DELETE FROM market_bar_revisions")
