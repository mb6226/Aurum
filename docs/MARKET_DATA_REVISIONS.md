# Point-in-Time Market Data Revision Ledger

Aurum now has a SQLite-backed append-only revision ledger for market bars. It
preserves source revision events instead of replacing a bar when a later
correction arrives.

## Record contract

Each revision records a stable revision ID, source ID, instrument ID, symbol,
observation/event time, source availability time, Aurum ingestion time, source
revision number, action (`upsert` or `cancel`), and original OHLCV values for
upserts.

All timestamps must be timezone-aware and are normalized to UTC. Availability
cannot precede observation time, and ingestion cannot precede availability.
OHLCV values must be finite and satisfy basic candle constraints. Negative
prices are not globally prohibited because instrument conventions determine
whether they are valid.

## As-of resolution

`MarketDataRevisionStore.select_as_of(as_of, mode=...)` first filters out
revisions that were not available by the requested cutoff. It then resolves
each source/instrument/observation key using one explicit mode:

- `first_known`: earliest version available by the cutoff;
- `latest_known`: latest version available by the cutoff.

A later cancellation remains a version event. It removes the observation from
the default active view only after its availability time; set
`include_cancelled=True` to inspect cancellation state. Revisions from
different sources are never silently ranked against one another.

Exact replay of an identical revision ID and payload is idempotent. Reusing an
ID with different content or conflicting source revision identity fails.
SQLite triggers reject UPDATE and DELETE operations on the revision table.

## Important boundaries

The ledger can only preserve revisions that a provider actually supplies. It
does not reconstruct corrections absent from the source archive, verify that
vendor availability semantics are truthful, or make legacy MEGA bars point-in-
time eligible. Source availability semantics must still be independently
documented and attested before strict PIT research. The store is append-only
through its API and SQLite triggers, but it is not a tamper-proof external
ledger against a privileged database administrator.

This is a storage and reproducibility primitive, not a second-vendor adapter
or backtesting engine. Keep immutable source snapshots and their hashes as
separate lineage artifacts.
