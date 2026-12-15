"""
Data models passed between pipeline stages.

Dataclasses give named, typed fields instead of loose dicts, so a typo in a
field name fails loudly and IDEs can autocomplete. Field order = column order
in the output files; the matching Parquet schemas live in `writer.py`.
"""

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Club:
    name: str
    transfermarkt_id: str
    short_name: str
    league: str
    league_code: str


@dataclass
class Player:
    """One row of a club's performance-data page (job `stats`)."""
    player_id: int          # Transfermarkt id - the key for joining with PlayerValue
    name: str
    club: str
    short_name: str
    shirt_number: int
    position: str
    age: int
    nationality: str
    in_squad: int
    games: int
    goals: int
    assists: int
    minutes_played: int
    season: str             # e.g. "2024/2025"
    scraped_date: date      # day the data was scraped
    league: str


@dataclass
class PlayerValue:
    """
    One row of a club's detailed squad page (job `values`).

    Fields that Transfermarkt may leave empty are Optional and become NULL,
    not 0 - a player without a market value is not worth €0.
    """
    player_id: int
    name: str
    club: str
    position: str
    date_of_birth: date | None
    age: int | None
    nationality: str
    height_cm: int | None
    foot: str | None
    joined: date | None
    signed_from: str | None
    contract_until: date | None
    market_value_eur: int | None
    season: str
    scraped_date: date
    league: str
