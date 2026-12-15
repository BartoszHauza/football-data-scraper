"""
Notifications for unattended (cron) runs, sent through ntfy (https://ntfy.sh).

ntfy needs no account and no password: a message is a plain HTTP POST to a
"topic". The `Email` header makes the ntfy server forward the message as an
e-mail, and the ntfy phone app can show it as a push notification as well.

Anyone who knows a topic's name can read it, so the topic should be a random,
unguessable string. Everything is configured in .env (see .env.example).
Send a test message with:

    python -m football_scraper.notify
"""

import logging
import socket
import sys
import urllib.error
import urllib.request

from . import config

log = logging.getLogger(__name__)


def is_configured() -> bool:
    return bool(config.NTFY_TOPIC)


def build_request(subject: str, body: str) -> urllib.request.Request:
    headers = {
        # HTTP headers must be ASCII - subjects are kept in English on purpose.
        "Title": f"football_scraper@{socket.gethostname()}: {subject}",
        "Tags": "soccer,warning",
    }
    if config.NOTIFY_EMAIL:
        headers["Email"] = config.NOTIFY_EMAIL
    if config.NTFY_TOKEN:
        # ntfy.sh forwards e-mails only for logged-in users. An access token
        # (not the account password) can be revoked any time in the ntfy web app.
        headers["Authorization"] = f"Bearer {config.NTFY_TOKEN}"
    return urllib.request.Request(
        f"{config.NTFY_SERVER.rstrip('/')}/{config.NTFY_TOPIC}",
        data=body.encode("utf-8"),
        headers=headers,
        method="POST",
    )


def send_notification(subject: str, body: str) -> bool:
    """
    Send a notification. Never raises: a broken notification setup must not
    hide the scraper's real error, so problems are only logged.
    Returns True if ntfy accepted the message.
    """
    if not is_configured():
        log.warning("Notifications not configured (NTFY_TOPIC in .env) - not sending: %s", subject)
        return False

    try:
        with urllib.request.urlopen(build_request(subject, body), timeout=30) as response:
            response.read()
    except urllib.error.HTTPError as exc:
        # ntfy explains the problem in the response body, e.g. a rate limit.
        log.error("Notification rejected by ntfy (HTTP %s): %s",
                  exc.code, exc.read().decode("utf-8", "replace").strip())
        return False
    except Exception:
        log.exception("Could not send notification")
        return False

    log.info("Notification sent%s: %s",
             f" (+ e-mail to {config.NOTIFY_EMAIL})" if config.NOTIFY_EMAIL else "", subject)
    return True


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    ok = send_notification("Test notification",
                           "Notifications from the Transfermarkt scraper are working.")
    sys.exit(0 if ok else 1)
