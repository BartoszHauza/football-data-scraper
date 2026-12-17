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
# After a fully successful upload, local Parquet + CSV files older than
# PRUNE_DAYS (default 4) are deleted if the lake holds them - so the machine
# keeps roughly the latest snapshot only. PRUNE_DAYS=0 disables it.
#
# Notifications (ntfy): failures are reported by the Python modules; a fully
# successful run sends a short summary from here. NOTIFY_SUCCESS=0 turns that
# off (backfill.sh sends one summary at the end instead of one per season).
#
# Exit code = the scraper's exit code (non-zero if any club failed), or 3 if
# only the upload failed, so cron or a monitoring wrapper can react.
# ------------------------------------------------------------
set -uo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
mkdir -p logs

job=${1:-}
started=$(date +%s)

flock logs/.scraper.lock venv/bin/python -m football_scraper "$@"
scrape_code=$?

upload_args=()
[[ " $* " == *" --test "* ]] && upload_args+=(--test)
prune_days=${PRUNE_DAYS:-4}
[[ "$prune_days" != 0 ]] && upload_args+=(--prune-days "$prune_days")

if grep -qs '^ADLS_SAS_TOKEN=.' .env; then
    upload_out=$(venv/bin/python -m football_scraper.upload "${upload_args[@]}" 2>&1)
    upload_code=$?
    echo "$upload_out"
    upload_summary=$(grep -o 'Uploaded: .*' <<< "$upload_out" | tail -1)
else
    echo "ADLS not configured in .env - skipping upload"
    upload_code=0
    upload_summary="upload skipped (ADLS not configured)"
fi

if (( scrape_code == 0 && upload_code == 0 )) && [[ "${NOTIFY_SUCCESS:-1}" != 0 ]]; then
    log_file=$(ls -t logs/"${job}"_*.log 2>/dev/null | head -1)
    scrape_summary=$(grep -o 'Clubs succeeded: .*' "$log_file" 2>/dev/null | tail -1)
    minutes=$(( ($(date +%s) - started) / 60 ))
    venv/bin/python -m football_scraper.notify --success "Job finished: $*" \
        "Scrape: ${scrape_summary:-?}
Data lake: ${upload_summary:-?}
Duration: ${minutes} min" || true
fi

if (( scrape_code != 0 )); then
    exit "$scrape_code"
fi
(( upload_code == 0 )) || exit 3
