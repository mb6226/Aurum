# MEGA.nz ingestion with GitHub Actions

Aurum authenticates to the MEGA account at runtime using GitHub Actions Secrets.
Credentials are never written to the repository or printed in logs.

## Configure repository secrets

In GitHub, open **Settings → Secrets and variables → Actions → New repository secret** and add:

- `MEGA_EMAIL`: the MEGA account email address.
- `MEGA_PASSWORD`: the MEGA account password.

Add a repository Actions variable (not a secret) named `MEGA_REMOTE_PATH` containing the folder path inside the MEGA account, for example `AurumData/Market`. Use `/` for the account root only if the intended dataset is stored there.

## Supported input files

The initial ingestion pipeline reads CSV and Parquet files recursively. Files are downloaded into the runner's temporary workspace, normalized, and analyzed. The processed Parquet file and Markdown/JSON reports are uploaded as workflow artifacts; raw data is not committed to Git.

## Run

Open **Actions → Aurum Data Pipeline → Run workflow**. The workflow also runs daily on a UTC schedule.

## Security notes

- Never put credentials in workflow YAML, source files, command-line arguments, or commit history.
- Rotate the MEGA password if it has ever been committed or shared.
- Use a dedicated MEGA account with read-only access to the data where possible.
- GitHub-hosted runners are ephemeral; downloaded source files are removed when the job ends.
- The current pipeline supports account-owned MEGA folders. Shared-link ingestion and encrypted/unsupported file formats are not enabled in this first iteration.
