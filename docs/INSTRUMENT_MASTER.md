# Canonical Instrument Master

Aurum separates an instrument's identity from the symbols used by data vendors.

## Model

- `CanonicalInstrument` stores a stable internal ID, display symbol, asset class, instrument type, and optional currency, unit, venue, contract, and metadata fields.
- `ProviderInstrumentMapping` binds a provider-scoped source symbol to one canonical ID over a timezone-aware validity interval.
- `InstrumentMaster` stores instruments and mappings in SQLite and resolves mappings at a requested point in time.

A symbol is never treated as globally unique. A mapping must reference a registered canonical instrument. Overlapping validity intervals for the same provider and source symbol are rejected; unresolved symbols fail closed. Reassignment is allowed only across non-overlapping effective intervals.

## Initial six-market policy

The current MEGA labels (DJ30, EURUSD, USDINDEX, WTI, XAUUSD, BTCUSD) are source symbols, not sufficient instrument specifications. Do not infer venue, spot-vs-CFD-vs-future, contract month, quote basis, price unit, volume unit, or trading calendar from the label alone. Register verified details as they become available; keep unknown attributes unset.

## Governance and limitations

Mappings should carry source evidence and an approval identity. The initial SQLite store records those fields but does not yet implement a privileged approval workflow, immutable mapping history, or provider API discovery. Do not automatically merge instruments based on matching display symbols. A production adapter must preserve raw provider identifiers and use effective-dated mappings.

The model is deliberately internal and does not claim that every instrument has a FIGI, ISIN, MIC, or other public identifier. External identifier namespaces can be added as separate, source-qualified identifiers.
