"""
Central configuration.

Machine-specific settings (the Chrome profile location) are read from
environment variables, which can be put in a local, git-ignored `.env`
file - see `.env.example`.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# Project root = the folder that contains the `football_scraper` package.
# Using a path relative to this file makes the project work no matter
# which directory the script is launched from.
BASE_DIR = Path(__file__).resolve().parent.parent

# Load key=value pairs from .env into os.environ (no-op if the file is missing).
load_dotenv(BASE_DIR / ".env")

# --- Output -----------------------------------------------------------------
DATA_DIR = BASE_DIR / "data"
TEST_DATA_DIR = DATA_DIR / "test"
LOG_DIR = BASE_DIR / "logs"

# --- Browser ----------------------------------------------------------------
# A persistent Chrome profile keeps cookies between runs. Once the AWS WAF
# "Human Verification" challenge is passed, the cookie stored here lets the
# following runs go through without being challenged again.
CHROME_PROFILE_DIR = Path(
    os.getenv("CHROME_PROFILE_DIR", "~/chrome_profile_transfermarkt")
).expanduser()

# How long (seconds) to wait for the WAF challenge to clear on the virtual
# display (Xvfb) before giving up on a page.
WAF_TIMEOUT = 60

# --- Politeness / rate limiting ----------------------------------------------
# Base pause between page loads plus a random jitter. Randomness makes the
# traffic look less robotic and keeps the load on the site low.
REQUEST_DELAY = 8
RANDOM_DELAY_RANGE = (3, 8)

# --- Test mode ---------------------------------------------------------------
# With --test only this many clubs per league are scraped (fast smoke test).
TEST_CLUBS_PER_LEAGUE = 2

# --- Notifications ---------------------------------------------------------------
# When a scheduled run fails (e.g. the WAF cookie expired), a message is sent
# through ntfy (no account, no password - see notify.py). The topic name acts
# as the only "secret", so use a random one. Empty NTFY_TOPIC = notifications off.
NTFY_SERVER = os.getenv("NTFY_SERVER", "https://ntfy.sh")
NTFY_TOPIC = os.getenv("NTFY_TOPIC", "")
NOTIFY_EMAIL = os.getenv("NOTIFY_EMAIL", "")   # optional: ntfy forwards the message here
NTFY_TOKEN = os.getenv("NTFY_TOKEN", "")       # needed for NOTIFY_EMAIL on ntfy.sh

# --- Data lake (ADLS Gen2) ---------------------------------------------------
# Parquet files are uploaded with `python -m football_scraper.upload`.
# ADLS_SAS_TOKEN: a SAS token scoped to the container (no account key) - it
# expires and can be revoked in the portal. Empty values = upload disabled.
ADLS_ACCOUNT = os.getenv("ADLS_ACCOUNT", "")          # storage account name
ADLS_CONTAINER = os.getenv("ADLS_CONTAINER", "")      # container (file system)
ADLS_SAS_TOKEN = os.getenv("ADLS_SAS_TOKEN", "")
ADLS_ROOT = os.getenv("ADLS_ROOT", "transfermarkt")   # folder inside the container
