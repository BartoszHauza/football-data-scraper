#!/usr/bin/env bash
# ------------------------------------------------------------
# Backfill closed seasons, one season per run_job.sh call (oldest first):
#
#   ./scripts/backfill.sh stats 1999 2025
#
# - Each season is uploaded to the data lake as soon as it is scraped.
# - The shared lock is released between seasons, so a scheduled cron job
#   can run in the gap instead of waiting for the whole backfill.
# - Resumable: league seasons already finished are skipped (--skip-done).
#   When the WAF session expires the backfill stops (a notification is sent);
#   after ./scripts/refresh_session.sh just start this script again.
# - Notifications: failures per season as usual, success once at the end.
# ------------------------------------------------------------
set -uo pipefail

if [ "$#" -ne 3 ]; then
    echo "usage: $0 JOB FROM_YEAR TO_YEAR   e.g. $0 stats 1999 2025" >&2
    exit 64
fi
job=$1 from=$2 to=$3

cd "$(dirname "${BASH_SOURCE[0]}")/.."
export NOTIFY_SUCCESS=0   # no "job finished" push for every single season
started=$(date +%s)

failed_seasons=()
for (( year = from; year <= to; year++ )); do
    echo "===== $(date '+%F %T') backfill $job $year/$((year + 1)) ====="
    ./scripts/run_job.sh "$job" --year "$year" --skip-done
    code=$?
    if (( code == 2 )); then
        echo "Session expired - stopping the backfill at $year. Refresh the session and rerun this script."
        exit 2
    fi
    (( code == 0 )) || failed_seasons+=("$year")
done

if (( ${#failed_seasons[@]} )); then
    echo "Finished with failures in seasons: ${failed_seasons[*]} - rerun this script to retry them."
    exit 1
fi
hours=$(( ($(date +%s) - started) / 3600 ))
rows=$(find data/_done/ -type f -newermt "@$started" -exec cat {} + 2>/dev/null | awk '{s += $1} END {print s + 0}')
echo "Backfill $job $from-$to complete."
venv/bin/python -m football_scraper.notify --success "Backfill complete: $job $from-$to" \
    "All $(( to - from + 1 )) seasons scraped and uploaded to the data lake.
Rows in this session: $rows
Duration of this session: ${hours} h" || true
