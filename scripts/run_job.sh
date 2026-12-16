#!/usr/bin/env bash
# ------------------------------------------------------------
# Run one scraper job to completion, then upload its Parquet files to the
# data lake (ADLS Gen2) - meant for cron / systemd timers.
# All arguments are passed through to the scraper:
#
#   ./scripts/run_job.sh stats --current
#   ./scripts/run_job.sh values --current
#
# Both jobs use the same Chrome profile, and Chrome cannot open one profile
# twice. A lock (flock) therefore makes a job wait until the other one has
# finished, so overlapping schedules never break each other.
#
# The upload runs even after a partly failed scrape: the rows that were saved
# should reach the lake too. It skips files already there, and does nothing
# if ADLS is not configured in .env.
#
# Exit code = the scraper's exit code (non-zero if any club failed), or 3 if
# only the upload failed, so cron or a monitoring wrapper can react.
# ------------------------------------------------------------
set -uo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
mkdir -p logs

flock logs/.scraper.lock venv/bin/python -m football_scraper "$@"
scrape_code=$?

upload_args=()
[[ " $* " == *" --test "* ]] && upload_args+=(--test)

if grep -qs '^ADLS_SAS_TOKEN=.' .env; then
    venv/bin/python -m football_scraper.upload "${upload_args[@]}"
    upload_code=$?
else
    echo "ADLS not configured in .env - skipping upload"
    upload_code=0
fi

if (( scrape_code != 0 )); then
    exit "$scrape_code"
fi
(( upload_code == 0 )) || exit 3
