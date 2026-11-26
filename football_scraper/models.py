"""
Data models passed between pipeline stages.

Dataclasses give named, typed fields instead of loose dicts, so a typo in a
field name fails loudly and IDEs can autocomplete.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Club:
    name: str
    transfermarkt_id: str
    short_name: str
    league: str
    league_code: str


@dataclass
class Player:
    # Field order = column order in the CSV file.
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
    season: str     # e.g. "2024/2025"
    date: str       # day the data was scraped, ISO format "YYYY-MM-DD"
    league: str
