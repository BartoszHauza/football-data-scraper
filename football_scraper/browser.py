"""
Browser session - everything related to driving Chrome.

Why a real browser instead of `requests`?
Transfermarkt sits behind AWS WAF, which answers plain HTTP clients with a
JavaScript "Human Verification" challenge. A real Chrome executes that
JavaScript, and `undetected-chromedriver` patches the automation fingerprints
(e.g. `navigator.webdriver`) that would otherwise give Selenium away.

Two display modes:
* virtual (default) - Chrome runs in a normal, non-headless mode, but on an
  invisible Xvfb screen. Headless Chrome is easier for WAFs to detect, Xvfb
  is not, and it works over SSH on a machine without a monitor.
* headed (--headed) - Chrome opens on your real screen and the script waits
  for you to solve the challenge by hand. Used once to "warm up" the profile.
"""

import logging
import random
import re
import shutil
import subprocess
import time

from . import config

log = logging.getLogger(__name__)

WAF_PAGE_TITLE = "Human Verification"


class SessionExpiredError(RuntimeError):
    """
    The WAF challenge did not clear on its own - the verification cookie in
    the Chrome profile has expired and a human has to solve it again
    (scripts/refresh_session.sh). Retrying other pages is pointless, so the
    pipeline stops the whole run when it sees this error.
    """


def installed_chrome_major() -> int | None:
    """
    Major version of the installed Chrome, e.g. 158.

    Without it, undetected-chromedriver downloads the *newest* ChromeDriver,
    which refuses to start when Chrome itself hasn't auto-updated yet
    ("This version of ChromeDriver only supports Chrome version 159").
    Returns None (= let uc decide) if the version can't be detected.
    """
    for binary in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        path = shutil.which(binary)
        if not path:
            continue
        try:
            out = subprocess.run([path, "--version"], capture_output=True,
                                 text=True, timeout=10).stdout
        except (OSError, subprocess.SubprocessError):
            continue
        match = re.search(r"(\d+)\.\d+\.\d+", out)
        if match:
            return int(match.group(1))
    return None


class BrowserSession:
    """
    One Chrome instance shared by the whole run (starting Chrome is slow).

    Used as a context manager so Chrome and Xvfb are always shut down,
    even when the run crashes:

        with BrowserSession() as browser:
            html = browser.get_page(url)
    """

    def __init__(self, headed: bool = False):
        self.headed = headed
        self._display = None
        self._driver = None

    # --- lifecycle -----------------------------------------------------------
    def __enter__(self) -> "BrowserSession":
        # Imported here, not at module level, so that the parser and the
        # tests can be used without Chrome/Xvfb installed.
        import undetected_chromedriver as uc

        if not self.headed:
            from pyvirtualdisplay import Display
            self._display = Display(visible=False, size=(1920, 1080))
            self._display.start()
            log.info("Virtual display (Xvfb) started")

        options = uc.ChromeOptions()
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        options.add_argument("--window-size=1920,1080")
        options.add_argument(f"--user-data-dir={config.CHROME_PROFILE_DIR}")

        log.info("Starting Chrome (profile: %s)", config.CHROME_PROFILE_DIR)
        self._driver = uc.Chrome(options=options, version_main=installed_chrome_major())
        return self

    def __exit__(self, *exc_info) -> None:
        if self._driver is not None:
            self._driver.quit()
            log.info("Chrome closed")
        if self._display is not None:
            self._display.stop()
            log.info("Virtual display stopped")

    # --- public API ----------------------------------------------------------
    def get_page(self, url: str) -> str:
        """Open `url`, pass the WAF check, behave like a human, return the HTML."""
        log.debug("GET %s", url)
        self._driver.get(url)
        self._wait_for_verification()
        self._simulate_reading()
        html = self._driver.page_source
        self._polite_pause()
        return html

    # --- internals -----------------------------------------------------------
    def _wait_for_verification(self) -> None:
        """
        If the WAF challenge page is shown, wait until it disappears.

        Headed mode waits indefinitely (a human is solving it). Virtual mode
        gives the challenge WAF_TIMEOUT seconds to auto-resolve and then
        raises SessionExpiredError.
        """
        if WAF_PAGE_TITLE not in self._driver.title:
            return

        if self.headed:
            log.warning("Human verification required - solve it in the Chrome window")
            while WAF_PAGE_TITLE in self._driver.title:
                time.sleep(2)
            log.info("Verification passed")
            return

        log.warning("WAF challenge detected, waiting up to %ss", config.WAF_TIMEOUT)
        deadline = time.time() + config.WAF_TIMEOUT
        while time.time() < deadline:
            time.sleep(5)
            if WAF_PAGE_TITLE not in self._driver.title:
                log.info("Verification passed")
                return

        raise SessionExpiredError(
            f"WAF challenge not cleared within {config.WAF_TIMEOUT}s. "
            "Run scripts/refresh_session.sh to solve it once in a visible Chrome window."
        )

    def _simulate_reading(self) -> None:
        """Scroll down and back up with random pauses, like a person skimming the page."""
        time.sleep(random.uniform(2, 4))
        for y in (500, 1000, 0):
            self._driver.execute_script(f"window.scrollTo(0, {y})")
            time.sleep(random.uniform(1, 2))

    @staticmethod
    def _polite_pause() -> None:
        """Rate limiting: base delay + random jitter between consecutive pages."""
        delay = config.REQUEST_DELAY + random.uniform(*config.RANDOM_DELAY_RANGE)
        log.debug("Sleeping %.1fs", delay)
        time.sleep(delay)
