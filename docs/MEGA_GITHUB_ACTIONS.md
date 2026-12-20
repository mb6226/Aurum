# MEGA.nz ingestion with GitHub Actions

Aurum authenticates to the MEGA account at runtime using GitHub Actions Secrets.
Credentials are never written to the repository or printed in logs.

## Configure repository secrets

In GitHub, open **Settings → Secrets and variables → Actions → New repository secret** and add:

- `MEGA_EMAIL`: the MEGA account email address.
- `MEGA_PASSWORD`: the MEGA account password.

Add a repository Actions variable (not a secret) named `MEGA_REMOTE_PATH` containing the folder path inside the MEGA account, for example `AurumData/Market`. Use `/` for the account root only if the intended dataset is stored there.

## Supported input files

The ingestion pipeline inventories supported CSV, gzip-compressed CSV, and Parquet files before loading data. It requires all six configured markets and rejects unrecognized source paths. To keep long M1 histories within runner memory, it processes one market at a time and writes six independent Parquet partitions under `data/processed/markets/`. Each market partition receives a content-addressed SHA-256 snapshot and is then used for its own eight-specialist Phase A report. Raw data is not committed to Git.

The per-market integrity summary includes row counts, date coverage, duplicate timestamps, invalid OHLC bounds, nonpositive closes, negative volume, and intervals longer than one minute. Without an explicit vendor-specific calendar, longer intervals remain **potential gaps** and are not classified as missing bars.

### Session-aware M1 gap classification

Aurum includes a configurable session calendar engine with IANA timezones, weekly sessions, overnight windows, holidays, and date-specific early-close/exception overrides. It handles daylight-saving changes through Python's timezone database. No session hours are assumed for DJ30, EURUSD, USDINDEX, WTI, XAUUSD, or BTCUSD.

Set the optional Actions variable `AURUM_MARKET_SESSIONS_JSON` to a JSON object keyed by market symbol after verifying the exact MEGA/vendor instrument schedule and timestamp convention. Example schema (illustrative only; **not** a recommended schedule):

```json
{
  "EURUSD": {
    "timezone": "Europe/London",
    "timestamp_convention": "bar_open",
    "sessions": [
      {"open": "07:00", "close": "17:00", "weekdays": [0, 1, 2, 3, 4]}
    ],
    "holidays": ["2026-12-25"],
    "date_overrides": {
      "2026-12-24": [{"open": "07:00", "close": "12:00", "weekdays": [0, 1, 2, 3, 4]}]
    }
  }
}
```

Session boundaries use local time and half-open intervals: open inclusive, close exclusive. `weekdays` use Monday=0 through Sunday=6 and refer to the session opening date; equal open/close times represent a full local day. Overnight sessions are supported. `holidays` are full local-date closures, while `date_overrides` replace the regular schedule for that opening date (an empty list closes it).

The pipeline counts missing minute timestamps only inside configured sessions and reports closed-session minutes separately. Scanning is bounded to 10,080 minutes per gap episode; any truncated episodes are explicitly reported. Observed bars outside configured sessions are also counted. Unconfigured markets remain unclassified, and the engine does not infer broker/CFD trading hours from an asset class. Confirm source timestamp semantics before enabling a calendar; the engine currently requires bar-open timestamps.

## Run

Open **Actions → Aurum Data Pipeline → Run workflow**. The workflow also runs daily on a UTC schedule.

## Security notes

- Never put credentials in workflow YAML, source files, command-line arguments, or commit history.
- Rotate the MEGA password if it has ever been committed or shared.
- Use a dedicated MEGA account with read-only access to the data where possible.
- GitHub-hosted runners are ephemeral; downloaded source files are removed when the job ends.
- The current pipeline supports account-owned MEGA folders. Shared-link ingestion and encrypted/unsupported file formats are not enabled in this first iteration.


### Per-market data quality and research readiness

Each market summary now contains a `quality_report` with independent dimensions for timestamp integrity, OHLCV validity, session completeness, session conformity, and availability provenance. The report includes a weighted research-readiness score and a score-coverage percentage so unknown calendar dimensions cannot be mistaken for successful checks. Invalid source timestamps are counted even though those rows are excluded from normalized Parquet outputs.

The default policy rejects negative and zero OHLC prices. Where the underlying instrument can legitimately trade at negative prices, configure an explicit, reviewed per-market override through the optional Actions variable `AURUM_MARKET_QUALITY_POLICIES_JSON`. Example schema (illustrative only):

```json
{
  "WTI": {
    "allow_negative_prices": true,
    "allow_zero_prices": false,
    "maximum_outside_session_fraction": 0.0
  }
}
```

This example must not be enabled without confirming whether the source represents a negative-price-capable futures contract or a broker CFD/spot instrument. A quality score is a triage signal, not proof that the data source is accurate. A market remains in review if its calendar is unconfigured or its historical availability semantics are not PIT-verified. Calendar scans cover gaps between observed bars, not unobserved dataset start/end boundaries.
