# Market Data Snapshot Reconciliation

Aurum's reconciliation engine compares two normalized OHLCV snapshots without
assuming either snapshot is authoritative. It is a deterministic diagnostic
primitive, not a second-vendor adapter and not an automatic data-cleaning step.

## Matching contract

- Rows are matched by uppercase `symbol` and UTC-normalized `date`.
- Both inputs must contain `open`, `high`, `low`, `close`, and `volume`.
- Duplicate symbol/timestamp keys are marked ambiguous and excluded from value
  comparison; the engine does not choose an arbitrary duplicate.
- Invalid timestamps and missing symbols are counted as invalid key rows.
- Missing observations on either side are reported separately.
- Numeric comparisons use explicit absolute and relative tolerances. Price and
  volume tolerances are independently configurable and default to exact match.
- Missing or non-finite field values become exceptions; they are never imputed.
- Inputs are not modified, sorted in place, corrected, or deleted.

## Interpretation and limitations

A mismatch proves only that the two pinned snapshots disagree. It does not prove
which value is correct or whether the cause is a bad source record. Before
assigning a cause, compare instrument identity, quote units, timestamp
bucketing/timezone, session boundaries, trade eligibility, price adjustments,
volume conventions, and vendor correction policy. In particular, two M1
providers may legitimately construct different bars.

The comparison requires callers to supply snapshot IDs. It does not independently
verify the SHA-256 manifest or retrieve historical revisions; callers should use
the content-addressed snapshots produced by `create_dataset_snapshot` and
retain the comparison output with both IDs. A later extension can connect
provider-native revision events and a second independent market-data source.

No cross-vendor reconciliation is claimed until a separately configured,
instrument-mapped provider exists. No current Aurum report should treat a
reconciliation result as proof of point-in-time eligibility.

## Example

```python
from aurum.quantitative.reconciliation import reconcile_market_data

result = reconcile_market_data(
    first_snapshot,
    second_snapshot,
    left_snapshot_id="sha256:...",
    right_snapshot_id="sha256:...",
    price_absolute_tolerance=0.00001,
)
```

The result contains summary counts, field-level exceptions, explicit tolerances,
and a warning that disagreement does not establish source truth.
