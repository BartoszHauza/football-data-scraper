"""
Pipeline orchestration - ties browser, parser and file output together.

Both jobs walk the same tree and differ only in which club page they open
and how they parse it:

    for each season:
        for each league:
            fetch league page  -> parse clubs
            for each club:
                fetch job page -> parse rows
            write league files (Parquet + CSV)

    job "stats"  -> performance page ("leistungsdaten") -> Player
    job "values" -> detailed squad page ("kader")       -> PlayerValue

Failures are isolated per club: one bad page is logged and counted, and the
run continues with the next club instead of losing hours of scraping.
The exception is an expired WAF session: every following page would fail too,
so the run stops at once (the rows collected so far are still saved).

A league + season scraped without any failure gets a marker file
(data/_done/<dataset>/<league>_<season>). With `skip_done` such leagues are
not scraped again, so a long backfill can be stopped and resumed. A league
that failed part-way has no marker and is scraped again in full (a new,
complete snapshot file - the newest file of a league + season wins).
"""

import logging
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Callable

from . import config
from .browser import BrowserSession, SessionExpiredError
from .leagues import League, club_squad_url, club_stats_url
from .models import Club
from .parser import parse_clubs, parse_market_values, parse_players
from .writer import save

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Job:
    name: str                                       # CLI name
    dataset: str                                    # output folder name
    club_url: Callable[[str, int], str]             # (club_id, year) -> URL
    parse: Callable[[str, Club, str, date], list]   # (html, club, season, scraped_date) -> rows
    description: str


JOBS: dict[str, Job] = {
    job.name: job
    for job in [
        Job("stats", "player_stats", club_stats_url, parse_players,
            "player statistics: games, goals, assists, minutes"),
        Job("values", "market_values", club_squad_url, parse_market_values,
            "market values + height, foot, contract (snapshot as of the scrape day)"),
    ]
}


@dataclass
class RunStats:
    succeeded: int = 0
    rows: int = 0
    failed: int = 0
    failures: list[str] = field(default_factory=list)   # "Serie A 2026/2027: Inter - <error>"
    session_expired: bool = False

    def add_failure(self, what: str) -> None:
        self.failed += 1
        self.failures.append(what)


def current_season_year(today: date | None = None) -> int:
    """
    Start year of the current season. European seasons start in August:
    April 2026 -> 2025 (season 2025/2026), September 2026 -> 2026.
    """
    today = today or date.today()
    return today.year if today.month >= 8 else today.year - 1


def season_label(year: int) -> str:
    return f"{year}/{year + 1}"


def done_marker(output_dir, dataset: str, league_key: str, year: int):
    return output_dir / "_done" / dataset / f"{league_key}_{year}_{year + 1}"


def run(
    job: Job,
    years: list[int],
    leagues: list[League],
    *,
    test_mode: bool = False,
    headed: bool = False,
    skip_done: bool = False,
) -> RunStats:
    """Entry point of a whole job. Returns how many clubs succeeded / failed."""
    output_dir = config.TEST_DATA_DIR if test_mode else config.DATA_DIR
    club_limit = config.TEST_CLUBS_PER_LEAGUE if test_mode else None
    run_at = datetime.now()   # one timestamp for all files of this run

    log.info("Job: %s | seasons: %s | leagues: %s | mode: %s",
             job.name,
             ", ".join(season_label(y) for y in years),
             ", ".join(lg.name for lg in leagues),
             "TEST" if test_mode else "FULL")

    todo = [(year, league) for year in years for league in leagues
            if not (skip_done and done_marker(output_dir, job.dataset, league.key, year).exists())]
    if skip_done and len(todo) < len(years) * len(leagues):
        log.info("Skipping %d league season(s) already done", len(years) * len(leagues) - len(todo))

    total = RunStats()
    if not todo:
        log.info("Nothing to do.")
        return total

    with BrowserSession(headed=headed) as browser:
        try:
            for year, league in todo:
                _scrape_league(browser, job, league, year,
                               club_limit, run_at, output_dir, total)
        except SessionExpiredError as exc:
            log.error("Stopping the run: %s", exc)
            total.session_expired = True

    log.info("Done. Clubs succeeded: %d, failed: %d, rows: %d", total.succeeded, total.failed, total.rows)
    return total


def _scrape_league(browser, job, league, year, club_limit, run_at, output_dir,
                   stats: RunStats) -> None:
    """Scrape one league into `stats`. Lets SessionExpiredError through to stop the run."""
    season = season_label(year)
    log.info("=== %s %s ===", league.name, season)

    try:
        clubs = parse_clubs(browser.get_page(league.clubs_url(year)), league)
    except SessionExpiredError:
        raise
    except Exception as exc:
        log.exception("Could not load club list for %s %s - skipping league", league.name, season)
        # Counted as a failure so the exit code tells cron something went wrong.
        stats.add_failure(f"{league.name} {season}: club list - {exc}")
        return

    clubs = clubs[:club_limit] if club_limit else clubs
    log.info("Found %d clubs", len(clubs))

    league_rows = []
    failures_before = stats.failed
    try:
        for i, club in enumerate(clubs, start=1):
            try:
                html = browser.get_page(job.club_url(club.transfermarkt_id, year))
                rows = job.parse(html, club, season, run_at.date())
                if not rows:
                    raise ValueError("no players parsed")
            except SessionExpiredError:
                raise
            except Exception as exc:
                log.error("[%d/%d] %s - FAILED: %s", i, len(clubs), club.name, exc)
                stats.add_failure(f"{league.name} {season}: {club.name} - {exc}")
                continue

            league_rows.extend(rows)
            stats.succeeded += 1
            stats.rows += len(rows)
            log.info("[%d/%d] %s - %d players", i, len(clubs), club.name, len(rows))
    finally:
        # One file per league, written after its clubs are collected -
        # also when the run is being stopped, so finished clubs are kept.
        save(league_rows, job.dataset, league.key, year, run_at, output_dir)

    # Reached only when the loop was not interrupted by an expired session.
    if clubs and stats.failed == failures_before:
        marker = done_marker(output_dir, job.dataset, league.key, year)
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(f"{len(league_rows)} rows, {run_at:%Y-%m-%d %H:%M}\n")
