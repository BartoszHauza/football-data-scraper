"""
Command-line interface. Run with:  python -m football_scraper --help
"""

import argparse
import logging
import sys
from datetime import datetime

from . import config
from .leagues import LEAGUES
from .notify import send_notification
from .pipeline import JOBS, RunStats, current_season_year, run

# Exit codes - scripts/run_job.sh and cron see these.
EXIT_OK = 0
EXIT_FAILURES = 1          # some clubs/leagues failed, or the run crashed
EXIT_SESSION_EXPIRED = 2   # WAF cookie expired -> scripts/refresh_session.sh

log = logging.getLogger("football_scraper")

EXAMPLES = """\
examples:
  python -m football_scraper stats --current                # current season, all leagues
  python -m football_scraper values --current               # market values, all leagues
  python -m football_scraper stats --year 2024              # season 2024/2025
  python -m football_scraper stats --years 2020 2024        # several seasons
  python -m football_scraper stats --current --test         # quick smoke test (2 clubs/league)
  python -m football_scraper values --current --league premier_league serie_a
  python -m football_scraper stats --current --headed       # visible Chrome, solve WAF manually
  python -m football_scraper stats --year 2005 --skip-done  # skip leagues already done (resume)
"""


def parse_args(argv=None) -> argparse.Namespace:
    # Options shared by every job.
    common = argparse.ArgumentParser(add_help=False)
    season = common.add_mutually_exclusive_group(required=True)
    season.add_argument("--current", action="store_true",
                        help="current season (detected from today's date)")
    season.add_argument("--year", type=int, metavar="YEAR",
                        help="start year of a season, e.g. 2024 for 2024/2025")
    season.add_argument("--years", type=int, nargs="+", metavar="YEAR",
                        help="several seasons, e.g. 2022 2023 2024")

    common.add_argument("--league", nargs="+", choices=sorted(LEAGUES), metavar="KEY",
                        help=f"leagues to scrape (default: all). Choices: {', '.join(LEAGUES)}")
    common.add_argument("--test", action="store_true",
                        help=f"only {config.TEST_CLUBS_PER_LEAGUE} clubs per league, output to data/test/")
    common.add_argument("--headed", action="store_true",
                        help="show Chrome on the real display (no Xvfb) and wait for manual verification")
    common.add_argument("--skip-done", action="store_true",
                        help="skip league seasons already scraped without failures (resume a backfill)")
    common.add_argument("-v", "--verbose", action="store_true", help="debug logging")

    parser = argparse.ArgumentParser(
        prog="football_scraper",
        description="Scrape Transfermarkt data into Parquet + CSV files.",
        epilog=EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    jobs = parser.add_subparsers(dest="job", required=True, metavar="JOB")
    for job in JOBS.values():
        jobs.add_parser(job.name, parents=[common], help=job.description,
                        description=job.description)
    return parser.parse_args(argv)


def setup_logging(job: str, verbose: bool):
    """Log to the console and to a timestamped file in logs/. Returns the file path."""
    config.LOG_DIR.mkdir(exist_ok=True)
    log_file = config.LOG_DIR / f"{job}_{datetime.now():%Y%m%d_%H%M%S}.log"
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
        handlers=[logging.StreamHandler(sys.stdout),
                  logging.FileHandler(log_file, encoding="utf-8")],
    )
    # Selenium / urllib3 are very chatty on DEBUG.
    for noisy in ("selenium", "urllib3", "undetected_chromedriver"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    return log_file


def exit_code(stats: RunStats) -> int:
    if stats.session_expired:
        return EXIT_SESSION_EXPIRED
    return EXIT_FAILURES if stats.failed else EXIT_OK


def failure_report(argv: list[str], stats: RunStats, log_file) -> tuple[str, str]:
    """Subject and body of the notification sent after an unsuccessful run."""
    command = " ".join(argv)
    lines = [f"Command:  python -m football_scraper {command}",
             f"Clubs:    {stats.succeeded} succeeded, {stats.failed} failed",
             f"Log:      {log_file}", ""]

    if stats.session_expired:
        subject = "Transfermarkt session expired - action needed"
        lines += ["The WAF verification cookie has expired, so the run was stopped.",
                  "Rows scraped before that were saved.", "",
                  "Fix (at the computer, takes ~30 s):",
                  f"  {config.BASE_DIR}/scripts/refresh_session.sh {command}", "",
                  "A Chrome window opens - solve the verification, the job then reruns by itself.", ""]
    else:
        subject = f"{stats.failed} failure(s) in a scraper run"

    if stats.failures:
        lines += ["Failures:"] + [f"  - {f}" for f in stats.failures]
    return subject, "\n".join(lines)


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    args = parse_args(argv)
    log_file = setup_logging(args.job, args.verbose)

    if args.current:
        years = [current_season_year()]
    elif args.year:
        years = [args.year]
    else:
        years = sorted(set(args.years))

    leagues = [LEAGUES[key] for key in (args.league or LEAGUES)]

    try:
        stats = run(JOBS[args.job], years, leagues, test_mode=args.test, headed=args.headed,
                    skip_done=args.skip_done)
    except Exception as exc:
        # Unexpected crash (Chrome did not start, disk full...) - still tell someone.
        log.exception("Run crashed")
        send_notification(f"Scraper crashed: {type(exc).__name__}",
                   f"Command: python -m football_scraper {' '.join(argv)}\n"
                   f"Error:   {exc}\nLog:     {log_file}")
        return EXIT_FAILURES

    code = exit_code(stats)
    if code != EXIT_OK:
        send_notification(*failure_report(argv, stats, log_file))
    # Non-zero exit code lets cron / CI notice that something went wrong.
    return code


if __name__ == "__main__":
    sys.exit(main())
