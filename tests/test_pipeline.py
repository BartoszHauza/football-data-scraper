import csv
from datetime import date, datetime

import pytest

from football_scraper.__main__ import parse_args
from football_scraper.leagues import LEAGUES, club_stats_url
from football_scraper.models import Player
from football_scraper.pipeline import current_season_year
from football_scraper.csv_writer import build_filename, save_csv


@pytest.mark.parametrize("today, expected", [
    (date(2026, 4, 16), 2025),   # spring -> season started last year
    (date(2026, 7, 31), 2025),
    (date(2026, 8, 1), 2026),    # August -> new season
    (date(2026, 12, 1), 2026),
])
def test_current_season_year(today, expected):
    assert current_season_year(today) == expected


def test_urls():
    assert LEAGUES["serie_a"].clubs_url(2024) == (
        "https://www.transfermarkt.com/serie-a/startseite/wettbewerb/IT1/saison_id/2024"
    )
    assert club_stats_url("631", 2020) == (
        "https://www.transfermarkt.com/a/leistungsdaten/verein/631/saison_id/2020/plus/1"
    )


def test_build_filename():
    assert build_filename("Premier League", 2024, datetime(2026, 4, 23, 17, 56)) == (
        "Premier_League_2024_2025_20260423_1756.csv"
    )


def test_save_csv_roundtrip(tmp_path):
    player = Player("Cole Palmer", "Chelsea FC", "CHE", 20, "Attacking Midfield", 23,
                    "England", 52, 45, 18, 14, 3715, "2024/2025", "2026-04-23", "Premier League")
    path = save_csv([player], "Premier League", 2024, tmp_path)

    with open(path, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    assert rows[0]["name"] == "Cole Palmer"
    assert rows[0]["minutes_played"] == "3715"


def test_save_csv_skips_empty(tmp_path):
    assert save_csv([], "Premier League", 2024, tmp_path) is None


def test_cli_requires_a_season():
    with pytest.raises(SystemExit):
        parse_args([])


def test_cli_flags():
    args = parse_args(["--years", "2020", "2024", "--league", "serie_a", "--test"])
    assert args.years == [2020, 2024]
    assert args.league == ["serie_a"]
    assert args.test and not args.headed
