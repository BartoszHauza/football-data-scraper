"""
Pipeline orchestration - ties browser, parser and CSV export together.

    for each season:
        for each league:
            fetch league page  -> parse clubs
            for each club:
                fetch stats page -> parse players
            write league CSV

Failures are isolated per club: one bad page is logged and counted, and the
run continues with the next club instead of losing hours of scraping.
"""

import logging
from dataclasses import dataclass
from datetime import date

from . import config
from .browser import BrowserSession
from .csv_writer import save_csv
from .leagues import League, club_stats_url
from .parser import parse_clubs, parse_players

log = logging.getLogger(__name__)


@dataclass
class RunStats:
    succeeded: int = 0
    failed: int = 0

    def __iadd__(self, other: "RunStats") -> "RunStats":
        self.succeeded += other.succeeded
        self.failed += other.failed
        return self


def current_season_year(today: date | None = None) -> int:
    """
    Start year of the current season. European seasons start in August:
    April 2026 -> 2025 (season 2025/2026), September 2026 -> 2026.
    """
    today = today or date.today()
    return today.year if today.month >= 8 else today.year - 1


def season_label(year: int) -> str:
    return f"{year}/{year + 1}"


def run(
    years: list[int],
    leagues: list[League],
    *,
    test_mode: bool = False,
    headed: bool = False,
) -> RunStats:
    """Entry point of the whole scrape. Returns how many clubs succeeded / failed."""
    output_dir = config.TEST_DATA_DIR if test_mode else config.DATA_DIR
    club_limit = config.TEST_CLUBS_PER_LEAGUE if test_mode else None
    scraped_date = date.today().isoformat()

    log.info("Seasons: %s | leagues: %s | mode: %s",
             ", ".join(season_label(y) for y in years),
             ", ".join(lg.name for lg in leagues),
             "TEST" if test_mode else "FULL")

    total = RunStats()
    with BrowserSession(headed=headed) as browser:
        for year in years:
            for league in leagues:
                total += _scrape_league(browser, league, year,
                                        club_limit, scraped_date, output_dir)

    log.info("Done. Clubs succeeded: %d, failed: %d", total.succeeded, total.failed)
    return total


def _scrape_league(browser, league, year, club_limit, scraped_date, output_dir) -> RunStats:
    season = season_label(year)
    log.info("=== %s %s ===", league.name, season)

    try:
        clubs = parse_clubs(browser.get_page(league.clubs_url(year)), league)
    except Exception:
        log.exception("Could not load club list for %s %s - skipping league", league.name, season)
        return RunStats()

    clubs = clubs[:club_limit] if club_limit else clubs
    log.info("Found %d clubs", len(clubs))

    stats = RunStats()
    league_players = []

    for i, club in enumerate(clubs, start=1):
        try:
            html = browser.get_page(club_stats_url(club.transfermarkt_id, year))
            players = parse_players(html, club, season, scraped_date)
            if not players:
                raise ValueError("no players parsed")
        except Exception as exc:
            log.error("[%d/%d] %s - FAILED: %s", i, len(clubs), club.name, exc)
            stats.failed += 1
            continue

        league_players.extend(players)
        stats.succeeded += 1
        log.info("[%d/%d] %s - %d players", i, len(clubs), club.name, len(players))

    # One CSV per league, written after all its clubs are collected.
    save_csv(league_players, league.name, year, output_dir)
    return stats
