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

The per-market integrity summary includes row counts, date coverage, duplicate timestamps, invalid OHLC bounds, nonpositive closes, negative volume, and intervals longer than one minute. Longer intervals are reported as **potential gaps**, not automatically classified as missing bars: market sessions, holidays, and vendor conventions still need calendar-aware interpretation.

## Run

Open **Actions → Aurum Data Pipeline → Run workflow**. The workflow also runs daily on a UTC schedule.

## Security notes

- Never put credentials in workflow YAML, source files, command-line arguments, or commit history.
- Rotate the MEGA password if it has ever been committed or shared.
- Use a dedicated MEGA account with read-only access to the data where possible.
- GitHub-hosted runners are ephemeral; downloaded source files are removed when the job ends.
- The current pipeline supports account-owned MEGA folders. Shared-link ingestion and encrypted/unsupported file formats are not enabled in this first iteration.
