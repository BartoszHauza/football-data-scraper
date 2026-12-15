from datetime import date
from pathlib import Path

import pytest

from football_scraper.leagues import LEAGUES
from football_scraper.models import Club
from football_scraper.parser import (
    parse_clubs, parse_date, parse_height, parse_market_value, parse_market_values,
    parse_minutes, parse_players, player_id_from_href, to_int,
)

FIXTURES = Path(__file__).parent / "fixtures"
CHELSEA = Club("Chelsea FC", "631", "CHE", "Premier League", "GB1")


@pytest.fixture
def players():
    html = (FIXTURES / "club_stats.html").read_text(encoding="utf-8")
    return parse_players(html, CHELSEA, season="2024/2025", scraped_date=date(2026, 4, 23))


def test_parses_only_player_rows(players):
    # 3 players; the "Not used during this season" header row is skipped
    assert [p.name for p in players] == ["Robert Sánchez", "Cole Palmer", "Young Player"]


def test_player_fields(players):
    palmer = players[1]
    assert palmer.player_id == 568177
    assert palmer.shirt_number == 20
    assert palmer.position == "Attacking Midfield"
    assert palmer.age == 23
    assert palmer.nationality == "England"
    assert (palmer.in_squad, palmer.games, palmer.goals, palmer.assists) == (52, 45, 18, 14)
    assert palmer.minutes_played == 3715
    assert palmer.club == "Chelsea FC"
    assert palmer.league == "Premier League"
    assert palmer.season == "2024/2025"
    assert palmer.scraped_date == date(2026, 4, 23)


def test_multiple_nationalities_are_joined(players):
    assert players[0].nationality == "Spain, England"


def test_dash_values_become_zero(players):
    unused = players[2]
    assert unused.shirt_number == 0
    assert (unused.games, unused.goals, unused.minutes_played) == (0, 0, 0)


def test_missing_table_returns_empty_list():
    assert parse_players("<html></html>", CHELSEA, "2024/2025", date(2026, 4, 23)) == []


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


# --- market values (detailed squad page) -------------------------------------
@pytest.fixture
def squad():
    html = (FIXTURES / "club_squad.html").read_text(encoding="utf-8")
    return parse_market_values(html, CHELSEA, season="2026/2027", scraped_date=date(2026, 12, 15))


def test_squad_rows(squad):
    assert [v.name for v in squad] == [
        "Mike Penders", "Teddy Sharman-Lowe", "Mahdi Nicoll-Jazuli", "Unknown Player",
    ]


def test_squad_fields(squad):
    penders = squad[0]
    assert penders.player_id == 834397
    assert penders.position == "Goalkeeper"
    assert penders.date_of_birth == date(2005, 7, 31)
    assert penders.age == 21
    assert penders.nationality == "Belgium"
    assert penders.height_cm == 200
    assert penders.foot == "left"
    assert penders.joined == date(2024, 8, 27)
    assert penders.signed_from == "KRC Genk"
    assert penders.contract_until == date(2032, 6, 30)
    assert penders.market_value_eur == 25_000_000
    assert (penders.club, penders.league, penders.season) == ("Chelsea FC", "Premier League", "2026/2027")


def test_squad_thousands_and_missing_foot(squad):
    assert squad[1].market_value_eur == 500_000
    assert squad[2].foot is None


def test_squad_missing_values_are_null_not_zero(squad):
    unknown = squad[3]
    assert unknown.player_id == 999
    assert unknown.market_value_eur is None
    assert unknown.height_cm is None
    assert unknown.date_of_birth is None and unknown.age is None
    assert unknown.joined is None and unknown.contract_until is None
    assert unknown.signed_from is None


@pytest.mark.parametrize("text, expected", [
    ("€25.00M", 25_000_000),
    ("€500.0K", 500_000),
    ("€500k", 500_000),
    ("€1.20bn", 1_200_000_000),
    ("€1.25M", 1_250_000),
    ("-", None),
    ("", None),
])
def test_parse_market_value(text, expected):
    assert parse_market_value(text) == expected


def test_small_converters():
    assert parse_height("1,85m") == 185
    assert parse_height("-") is None
    assert parse_date("30/06/2032") == date(2032, 6, 30)
    assert parse_date("Jun 30, 2032") == date(2032, 6, 30)
    assert parse_date("-") is None
    assert player_id_from_href("/cole-palmer/profil/spieler/568177") == 568177
