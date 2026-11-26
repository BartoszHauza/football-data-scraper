from pathlib import Path

import pytest

from football_scraper.leagues import LEAGUES
from football_scraper.models import Club
from football_scraper.parser import parse_clubs, parse_minutes, parse_players, to_int

FIXTURES = Path(__file__).parent / "fixtures"
CHELSEA = Club("Chelsea FC", "631", "CHE", "Premier League", "GB1")


@pytest.fixture
def players():
    html = (FIXTURES / "club_stats.html").read_text(encoding="utf-8")
    return parse_players(html, CHELSEA, season="2024/2025", scraped_date="2026-04-23")


def test_parses_only_player_rows(players):
    # 3 players; the "Not used during this season" header row is skipped
    assert [p.name for p in players] == ["Robert Sánchez", "Cole Palmer", "Young Player"]


def test_player_fields(players):
    palmer = players[1]
    assert palmer.shirt_number == 20
    assert palmer.position == "Attacking Midfield"
    assert palmer.age == 23
    assert palmer.nationality == "England"
    assert (palmer.in_squad, palmer.games, palmer.goals, palmer.assists) == (52, 45, 18, 14)
    assert palmer.minutes_played == 3715
    assert palmer.club == "Chelsea FC"
    assert palmer.league == "Premier League"
    assert palmer.season == "2024/2025"
    assert palmer.date == "2026-04-23"


def test_multiple_nationalities_are_joined(players):
    assert players[0].nationality == "Spain, England"


def test_dash_values_become_zero(players):
    unused = players[2]
    assert unused.shirt_number == 0
    assert (unused.games, unused.goals, unused.minutes_played) == (0, 0, 0)


def test_missing_table_returns_empty_list():
    assert parse_players("<html></html>", CHELSEA, "2024/2025", "2026-04-23") == []


def test_parse_clubs_deduplicates_and_extracts_ids():
    html = (FIXTURES / "league_overview.html").read_text(encoding="utf-8")
    clubs = parse_clubs(html, LEAGUES["premier_league"])

    assert [(c.name, c.transfermarkt_id) for c in clubs] == [
        ("Manchester City", "281"),
        ("Chelsea FC", "631"),
        ("Arsenal FC", "11"),
    ]
    assert clubs[0].short_name == "MAN"
    assert all(c.league_code == "GB1" for c in clubs)


@pytest.mark.parametrize("raw, expected", [
    ("3.630'", 3630),
    ("90'", 90),
    ("-", 0),
    ("", 0),
])
def test_parse_minutes(raw, expected):
    assert parse_minutes(raw) == expected


@pytest.mark.parametrize("raw, expected", [
    ("12", 12), (" 7 ", 7), ("-", 0), (None, 0), ("abc", 0),
])
def test_to_int(raw, expected):
    assert to_int(raw) == expected
