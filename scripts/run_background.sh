#!/usr/bin/env bash
# ------------------------------------------------------------
# Start the scraper in the background (e.g. over SSH) so it keeps
# running after you log out. All arguments are passed through:
#
#   ./scripts/run_background.sh --current
#   ./scripts/run_background.sh --years 2022 2023 2024 --no-db
#
# Logs are written by the app itself to logs/scraper_<timestamp>.log
# ------------------------------------------------------------
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
source venv/bin/activate

mkdir -p logs
nohup python -m football_scraper "$@" > logs/nohup.out 2>&1 &
PID=$!

echo "Scraper started in background (PID $PID)"
echo "Follow:  tail -f \$(ls -t logs/scraper_*.log | head -1)"
echo "Stop:    kill $PID"
