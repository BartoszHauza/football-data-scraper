"""
HTML parsing - turns raw Transfermarkt pages into Club / Player objects.

This module is deliberately "pure": it receives an HTML string and returns
data. It knows nothing about browsers or files, which is why it can be
unit-tested offline with saved HTML fixtures (see tests/).
"""

import logging

from bs4 import BeautifulSoup

from .leagues import CLUB_LINK_SELECTOR, League
from .models import Club, Player

log = logging.getLogger(__name__)

# --- Column layout of the club stats table ("table.items") -------------------
# IMPORTANT: we use row.select("td"), which also returns <td> elements of the
# small table *nested* inside the player cell (photo / name / position).
# That is why the position is at index 4 and not 2:
#
#   0 shirt number | 1 player cell (wrapper) | 2 photo | 3 name | 4 position
#   5 age | 6 nationality (flag images) | 7 in squad | 8 appearances
#   9 goals | 10 assists | 11-16 own goals / subs / cards | 17 minutes played
COL_SHIRT_NUMBER = 0
COL_POSITION = 4
COL_AGE = 5
COL_NATIONALITY = 6
COL_IN_SQUAD = 7
COL_GAMES = 8
COL_GOALS = 9
COL_ASSISTS = 10
COL_MINUTES = 17
MIN_COLUMNS = COL_MINUTES + 1   # shorter rows are section headers, not players


def parse_clubs(html: str, league: League) -> list[Club]:
    """Extract the unique clubs from a league overview page."""
    soup = BeautifulSoup(html, "html.parser")
    clubs: dict[str, Club] = {}   # keyed by id -> automatic de-duplication

    for link in soup.select(CLUB_LINK_SELECTOR):
        club_id = _club_id_from_href(link.get("href", ""))
        if not club_id or club_id in clubs:
            # Each club is linked several times on the page (logo, name...).
            continue

        name = link.get_text(strip=True)
        clubs[club_id] = Club(
            name=name,
            transfermarkt_id=club_id,
            short_name=name[:3].upper(),
            league=league.name,
            league_code=league.code,
        )

    return list(clubs.values())


def parse_players(html: str, club: Club, season: str, scraped_date: str) -> list[Player]:
    """Extract all players from a club's performance-data page."""
    soup = BeautifulSoup(html, "html.parser")
    table = soup.select_one("table.items")
    if table is None:
        log.warning("No player table found for %s", club.name)
        return []

    players = []
    # Player rows alternate between the "odd" and "even" CSS classes.
    for row in table.select("tbody tr.odd, tbody tr.even"):
        cols = row.select("td")
        if len(cols) < MIN_COLUMNS:
            continue

        # Full player name = the link to the player's profile. We match on the
        # URL rather than just "span.hide-for-small a", because new signings
        # also have a "joined from <club>" badge in a hide-for-small span,
        # whose link (a club crest image) has no text.
        name_tag = row.select_one("span.hide-for-small a[href*='/profil/spieler/']")
        name = name_tag.get_text(strip=True) if name_tag else ""
        if not name:
            continue

        try:
            players.append(Player(
                name=name,
                club=club.name,
                short_name=club.short_name,
                shirt_number=to_int(cols[COL_SHIRT_NUMBER].get_text(strip=True)),
                position=cols[COL_POSITION].get_text(strip=True),
                age=to_int(cols[COL_AGE].get_text(strip=True)),
                # Dual nationals have several flags -> "Brazil, Portugal".
                nationality=", ".join(
                    img["title"] for img in cols[COL_NATIONALITY].select("img[title]")
                ),
                in_squad=to_int(cols[COL_IN_SQUAD].get_text(strip=True)),
                games=to_int(cols[COL_GAMES].get_text(strip=True)),
                goals=to_int(cols[COL_GOALS].get_text(strip=True)),
                assists=to_int(cols[COL_ASSISTS].get_text(strip=True)),
                minutes_played=parse_minutes(cols[COL_MINUTES].get_text(strip=True)),
                season=season,
                date=scraped_date,
                league=club.league,
            ))
        except Exception:
            # One malformed row must not kill the whole club.
            log.exception("Could not parse a row for %s", club.name)

    return players


def parse_minutes(text: str) -> int:
    """'3.611'' -> 3611. Transfermarkt uses '.' as thousands separator and a trailing '."""
    return to_int(text.replace("'", "").replace(".", "").replace(",", ""))


def to_int(value) -> int:
    """
    Convert a table cell to int. Returns 0 for empty or non-numeric cells
    (Transfermarkt shows '-' when a player has no appearances).
    """
    try:
        return int(float(str(value).strip().replace(",", ".")))
    except (ValueError, TypeError):
        return 0


def _club_id_from_href(href: str) -> str | None:
    """'/chelsea-fc/startseite/verein/631/saison_id/2024' -> '631'."""
    parts = href.split("/")
    try:
        return parts[parts.index("verein") + 1] or None
    except (ValueError, IndexError):
        return None
