# Market Data Source Readiness Assessment

Aurum separates source-readiness controls from source truth. A provider can pass
structural quality checks and still publish incorrect values; two providers can
agree while sharing the same upstream dependency or convention error.

## Dimensions

`assess_market_data_source` evaluates five dimensions:

- Provider identity and pinned source dataset reference.
- Explicit verification of provider-symbol to canonical-instrument mapping.
- Explicit verification of quote, price, volume, adjustment, and contract conventions.
- Explicit verification of observation-time versus availability-time semantics.
- The existing per-market data quality report.

Weights are 10%, 20%, 20%, 20%, and 30%, respectively. Unknown attestations are
excluded from the weighted score and reduce score coverage. A missing attestation
is not treated as a pass. An explicit failed control or blocked quality report
blocks readiness. All dimensions must pass for `ready_for_research_review`.

## Important limits

- Verification flags are operator attestations and must be backed by retained
  vendor documentation or other evidence; the function does not independently
  authenticate a vendor specification.
- The score is an operational readiness indicator, not a probability, vendor
  accuracy ranking, or investment signal.
- Cross-source concordance is deliberately not folded into either provider's
  score. First prove that the two feeds describe the same canonical instrument,
  quote basis, timestamp bucketing, sessions, and volume units. Then inspect the
  independent reconciliation output. Agreement does not establish truth.
- Strict point-in-time eligibility still requires verified availability
  semantics; a high readiness score cannot override non-PIT data.

## Example

```python
from aurum.quantitative.source_assessment import assess_market_data_source

assessment = assess_market_data_source(
    provider_id="provider_a",
    source_dataset_id="sha256:...",
    instrument_mapping_verified=True,
    quote_conventions_verified=None,
    availability_semantics_verified=False,
    quality_report=quality_report,
)
```

The example intentionally leaves quote conventions unknown and availability
semantics failed. It cannot be marked ready.
