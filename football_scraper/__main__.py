"""
Command-line interface. Run with:  python -m football_scraper --help
"""

import argparse
import logging
import sys
from datetime import datetime

from . import config
from .leagues import LEAGUES
from .pipeline import current_season_year, run

EXAMPLES = """\
examples:
  python -m football_scraper --current                 # current season, all leagues
  python -m football_scraper --year 2024               # season 2024/2025
  python -m football_scraper --years 2020 2024         # several seasons
  python -m football_scraper --current --test          # quick smoke test (2 clubs/league)
  python -m football_scraper --current --league premier_league serie_a
  python -m football_scraper --current --headed        # visible Chrome, solve WAF manually
"""


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="football_scraper",
        description="Scrape player statistics from Transfermarkt into CSV files.",
        epilog=EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    season = parser.add_mutually_exclusive_group(required=True)
    season.add_argument("--current", action="store_true",
                        help="current season (detected from today's date)")
    season.add_argument("--year", type=int, metavar="YEAR",
                        help="start year of a season, e.g. 2024 for 2024/2025")
    season.add_argument("--years", type=int, nargs="+", metavar="YEAR",
                        help="several seasons, e.g. 2022 2023 2024")

    parser.add_argument("--league", nargs="+", choices=sorted(LEAGUES), metavar="KEY",
                        help=f"leagues to scrape (default: all). Choices: {', '.join(LEAGUES)}")
    parser.add_argument("--test", action="store_true",
                        help=f"only {config.TEST_CLUBS_PER_LEAGUE} clubs per league, CSV to data/test/")
    parser.add_argument("--headed", action="store_true",
                        help="show Chrome on the real display (no Xvfb) and wait for manual verification")
    parser.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    return parser.parse_args(argv)


def setup_logging(verbose: bool) -> None:
    """Log to the console and to a timestamped file in logs/."""
    config.LOG_DIR.mkdir(exist_ok=True)
    log_file = config.LOG_DIR / f"scraper_{datetime.now():%Y%m%d_%H%M%S}.log"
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


def main(argv=None) -> int:
    args = parse_args(argv)
    setup_logging(args.verbose)

    if args.current:
        years = [current_season_year()]
    elif args.year:
        years = [args.year]
    else:
        years = sorted(set(args.years))

    leagues = [LEAGUES[key] for key in (args.league or LEAGUES)]

    stats = run(years, leagues, test_mode=args.test, headed=args.headed)
    # Non-zero exit code lets cron / CI notice that something went wrong.
    return 1 if stats.failed else 0


if __name__ == "__main__":
    sys.exit(main())
