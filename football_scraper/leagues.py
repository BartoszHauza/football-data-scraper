"""
League definitions.

Every Transfermarkt league page follows the same URL pattern, so a league is
fully described by its URL slug and competition code. Adding a new league is
a one-line change here - no other module needs to be touched.
"""

from dataclasses import dataclass

BASE_URL = "https://www.transfermarkt.com"

# CSS selector for club links in the league table. Club URLs look like
# /chelsea-fc/startseite/verein/631/saison_id/2024 - "verein" = "club" in German.
CLUB_LINK_SELECTOR = "td.hauptlink a[href*='/startseite/verein/']"


@dataclass(frozen=True)
class League:
    key: str    # internal identifier, used on the command line
    name: str   # human-readable name, used in CSV file names and data
    code: str   # Transfermarkt competition code (visible in the URL)
    slug: str   # URL slug of the competition

    def clubs_url(self, year: int) -> str:
        """League overview page listing all clubs for the season starting in `year`."""
        return f"{BASE_URL}/{self.slug}/startseite/wettbewerb/{self.code}/saison_id/{year}"


def club_stats_url(club_id: str, year: int) -> str:
    """
    Player performance page ("leistungsdaten") of a club.

    The slug segment ("/a/") is ignored by Transfermarkt - only the club id
    matters - so we don't need to know each club's URL name.
    `/plus/1` switches the table to the extended view, which contains
    the minutes-played column.
    """
    return f"{BASE_URL}/a/leistungsdaten/verein/{club_id}/saison_id/{year}/plus/1"


def club_squad_url(club_id: str, year: int) -> str:
    """
    Detailed squad page ("kader") of a club: market value, height, foot,
    contract... `/plus/1` = detailed view (without it most columns are missing).
    """
    return f"{BASE_URL}/a/kader/verein/{club_id}/saison_id/{year}/plus/1"


LEAGUES: dict[str, League] = {
    league.key: league
    for league in [
        League("premier_league", "Premier League", "GB1", "premier-league"),
        League("la_liga", "La Liga", "ES1", "laliga"),
        League("bundesliga", "Bundesliga", "L1", "bundesliga"),
        League("serie_a", "Serie A", "IT1", "serie-a"),
        League("ligue_1", "Ligue 1", "FR1", "ligue-1"),
        League("liga_portugal", "Liga Portugal", "PO1", "liga-portugal"),
    ]
}
