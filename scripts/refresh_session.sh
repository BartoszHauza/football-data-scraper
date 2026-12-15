#!/usr/bin/env bash
# ------------------------------------------------------------
# Solve the Transfermarkt verification once, then (optionally) rerun a job.
# Run it at the computer (it needs a screen), e.g. after the
# "session expired" e-mail:
#
#   ./scripts/refresh_session.sh                     # only refresh the session
#   ./scripts/refresh_session.sh stats --current     # refresh, then rerun the job
#
# A Chrome window opens; if the "Human Verification" page appears, solve it.
# The window closes by itself once the page loads.
# ------------------------------------------------------------
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
mkdir -p logs

# Same lock as run_job.sh - Chrome cannot open the profile while a job uses it.
flock logs/.scraper.lock venv/bin/python -m football_scraper.refresh

if [ "$#" -gt 0 ]; then
    echo "Session refreshed - rerunning: $*"
    exec ./scripts/run_job.sh "$@"
fi
