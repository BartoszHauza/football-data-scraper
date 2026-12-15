#!/usr/bin/env bash
# ------------------------------------------------------------
# Run one scraper job to completion - meant for cron / systemd timers.
# All arguments are passed through to the scraper:
#
#   ./scripts/run_job.sh stats --current
#   ./scripts/run_job.sh values --current
#
# Both jobs use the same Chrome profile, and Chrome cannot open one profile
# twice. A lock (flock) therefore makes a job wait until the other one has
# finished, so overlapping schedules never break each other.
#
# Exit code = the scraper's exit code (non-zero if any club failed),
# so cron's MAILTO or a monitoring wrapper can react to failures.
# ------------------------------------------------------------
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
mkdir -p logs

exec flock logs/.scraper.lock venv/bin/python -m football_scraper "$@"
