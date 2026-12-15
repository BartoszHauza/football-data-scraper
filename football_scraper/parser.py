"""
HTML parsing - turns raw Transfermarkt pages into Club / Player / PlayerValue objects.

This module is deliberately "pure": it receives an HTML string and returns
data. It knows nothing about browsers or files, which is why it can be
unit-tested offline with saved HTML fixtures (see tests/).
"""

import logging
import re
from datetime import date, datetime

from bs4 import BeautifulSoup

from .leagues import CLUB_LINK_SELECTOR, League
from .models import Club, Player, PlayerValue

log = logging.getLogger(__name__)

# Link to a player's profile: /cole-palmer/profil/spieler/568177
PLAYER_LINK_SELECTOR = "a[href*='/profil/spieler/']"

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

# --- Column layout of the detailed squad table ("kader", /plus/1) -------------
# Same nested-table effect as above:
#
#   0 shirt number | 1 player cell (wrapper) | 2 photo | 3 name | 4 position
#   5 date of birth (age) | 6 nationality | 7 height | 8 foot | 9 joined
#   10 signed from (club crest) | 11 contract until | 12 market value
SQUAD_COL_POSITION = 4
SQUAD_COL_BIRTH = 5
SQUAD_COL_NATIONALITY = 6
SQUAD_COL_HEIGHT = 7
SQUAD_COL_FOOT = 8
SQUAD_COL_JOINED = 9
SQUAD_COL_SIGNED_FROM = 10
SQUAD_COL_CONTRACT = 11
SQUAD_COL_MARKET_VALUE = 12
SQUAD_MIN_COLUMNS = SQUAD_COL_MARKET_VALUE + 1

# '€25.00M' / '€500.0K' / '€1.20bn' -> number + unit
MARKET_VALUE_RE = re.compile(r"([\d.,]+)\s*(bn|m|k)?", re.IGNORECASE)
MARKET_VALUE_UNITS = {"bn": 1_000_000_000, "m": 1_000_000, "k": 1_000, "": 1}
DATE_FORMATS = ("%d/%m/%Y", "%b %d, %Y", "%d.%m.%Y")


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


def parse_players(html: str, club: Club, season: str, scraped_date: date) -> list[Player]:
    """Extract all players from a club's performance-data page."""
    players = []
    for row, cols in _player_rows(html, club, MIN_COLUMNS):
        # Full player name = the link to the player's profile. We match on the
        # URL rather than just "span.hide-for-small a", because new signings
        # also have a "joined from <club>" badge in a hide-for-small span,
        # whose link (a club crest image) has no text.
        name_tag = row.select_one(f"span.hide-for-small {PLAYER_LINK_SELECTOR}")
        name = name_tag.get_text(strip=True) if name_tag else ""
        if not name:
            continue

        try:
            players.append(Player(
                player_id=player_id_from_href(name_tag["href"]),
                name=name,
                club=club.name,
                short_name=club.short_name,
                shirt_number=to_int(cols[COL_SHIRT_NUMBER].get_text(strip=True)),
                position=cols[COL_POSITION].get_text(strip=True),
                age=to_int(cols[COL_AGE].get_text(strip=True)),
                nationality=_nationality(cols[COL_NATIONALITY]),
                in_squad=to_int(cols[COL_IN_SQUAD].get_text(strip=True)),
                games=to_int(cols[COL_GAMES].get_text(strip=True)),
                goals=to_int(cols[COL_GOALS].get_text(strip=True)),
                assists=to_int(cols[COL_ASSISTS].get_text(strip=True)),
                minutes_played=parse_minutes(cols[COL_MINUTES].get_text(strip=True)),
                season=season,
                scraped_date=scraped_date,
                league=club.league,
            ))
        except Exception:
            # One malformed row must not kill the whole club.
            log.exception("Could not parse a row for %s", club.name)

    return players


def parse_market_values(html: str, club: Club, season: str, scraped_date: date) -> list[PlayerValue]:
    """Extract market value + contract data from a club's detailed squad page."""
    values = []
    for row, cols in _player_rows(html, club, SQUAD_MIN_COLUMNS):
        name_tag = row.select_one(f"td.hauptlink {PLAYER_LINK_SELECTOR}")
        name = name_tag.get_text(strip=True) if name_tag else ""
        if not name:
            continue

        try:
            birth_text = cols[SQUAD_COL_BIRTH].get_text(strip=True)   # '31/07/2005 (21)'
            age = re.search(r"\((\d+)\)", birth_text)
            signed_from = cols[SQUAD_COL_SIGNED_FROM].select_one("img[alt]")

            values.append(PlayerValue(
                player_id=player_id_from_href(name_tag["href"]),
                name=name,
                club=club.name,
                position=cols[SQUAD_COL_POSITION].get_text(strip=True),
                date_of_birth=parse_date(birth_text.split("(")[0]),
                age=int(age.group(1)) if age else None,
                nationality=_nationality(cols[SQUAD_COL_NATIONALITY]),
                height_cm=parse_height(cols[SQUAD_COL_HEIGHT].get_text(strip=True)),
                foot=cols[SQUAD_COL_FOOT].get_text(strip=True) or None,
                joined=parse_date(cols[SQUAD_COL_JOINED].get_text(strip=True)),
                signed_from=signed_from["alt"] if signed_from else None,
                contract_until=parse_date(cols[SQUAD_COL_CONTRACT].get_text(strip=True)),
                market_value_eur=parse_market_value(
                    cols[SQUAD_COL_MARKET_VALUE].get_text(strip=True)),
                season=season,
                scraped_date=scraped_date,
                league=club.league,
            ))
        except Exception:
            log.exception("Could not parse a squad row for %s", club.name)

    return values


# --- value converters (public, unit-tested) ----------------------------------
def parse_minutes(text: str) -> int:
    """'3.611'' -> 3611. Transfermarkt uses '.' as thousands separator and a trailing '."""
    return to_int(text.replace("'", "").replace(".", "").replace(",", ""))


def parse_market_value(text: str) -> int | None:
    """'€25.00M' -> 25000000, '€500.0K' -> 500000, '-' -> None."""
    match = MARKET_VALUE_RE.search(text)
    if not match:
        return None
    number = float(match.group(1).replace(",", "."))
    unit = (match.group(2) or "").lower()
    return round(number * MARKET_VALUE_UNITS[unit])


def parse_height(text: str) -> int | None:
    """'1,85m' -> 185, '-' -> None."""
    match = re.search(r"(\d)[,.](\d{2})", text)
    return int(match.group(1) + match.group(2)) if match else None


def parse_date(text: str) -> date | None:
    """'30/06/2032' -> date(2032, 6, 30); '-' or unknown format -> None."""
    text = text.strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def to_int(value) -> int:
    """
    Convert a table cell to int. Returns 0 for empty or non-numeric cells
    (Transfermarkt shows '-' when a player has no appearances).
    """
    try:
        return int(float(str(value).strip().replace(",", ".")))
    except (ValueError, TypeError):
        return 0


def player_id_from_href(href: str) -> int:
    """'/cole-palmer/profil/spieler/568177' -> 568177."""
    return int(href.rstrip("/").split("/spieler/")[1].split("/")[0])


# --- internals ---------------------------------------------------------------
def _player_rows(html: str, club: Club, min_columns: int):
    """Yield (row, cells) for every player row of the page's main table."""
    soup = BeautifulSoup(html, "html.parser")
    table = soup.select_one("table.items")
    if table is None:
        log.warning("No player table found for %s", club.name)
        return

    # Player rows alternate between the "odd" and "even" CSS classes.
    for row in table.select("tbody tr.odd, tbody tr.even"):
        cols = row.select("td")
        if len(cols) >= min_columns:
            yield row, cols


def _nationality(cell) -> str:
    """Dual nationals have several flags -> 'Brazil, Portugal'."""
    return ", ".join(img["title"] for img in cell.select("img[title]"))


def _club_id_from_href(href: str) -> str | None:
    """'/chelsea-fc/startseite/verein/631/saison_id/2024' -> '631'."""
    parts = href.split("/")
    try:
        return parts[parts.index("verein") + 1] or None
    except (ValueError, IndexError):
        return None
