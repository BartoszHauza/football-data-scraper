"""
Refresh the WAF session stored in the Chrome profile.

Opens a visible Chrome window on Transfermarkt. If the "Human Verification"
page appears, a person solves it; the new cookie is saved in the profile and
the following unattended runs pass again. Usually started through
scripts/refresh_session.sh, which also reruns the failed job afterwards.

    python -m football_scraper.refresh
"""

import logging
import sys

from .browser import BrowserSession
from .leagues import BASE_URL


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s",
                        datefmt="%H:%M:%S")
    # Headed mode waits as long as needed for the challenge to be solved.
    with BrowserSession(headed=True) as browser:
        browser.get_page(BASE_URL)
    logging.info("Session OK - the cookie is saved in the Chrome profile")
    return 0


if __name__ == "__main__":
    sys.exit(main())
