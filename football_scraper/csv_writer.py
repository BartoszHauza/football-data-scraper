"""CSV export - one file per league and season."""

import csv
import logging
from dataclasses import asdict, fields
from datetime import datetime
from pathlib import Path

from .models import Player

log = logging.getLogger(__name__)


def build_filename(league_name: str, year: int, now: datetime | None = None) -> str:
    """
    'Premier League', 2024 -> 'Premier_League_2024_2025_20260423_1756.csv'

    The timestamp makes every run produce a new file, so earlier snapshots
    are never overwritten and can be compared later.
    """
    now = now or datetime.now()
    return f"{league_name.replace(' ', '_')}_{year}_{year + 1}_{now:%Y%m%d_%H%M}.csv"


def save_csv(players: list[Player], league_name: str, year: int, output_dir: Path) -> Path | None:
    if not players:
        return None

    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / build_filename(league_name, year)

    # utf-8-sig writes a BOM so Excel shows accented names (Martínez, Ødegaard) correctly.
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=[field.name for field in fields(Player)])
        writer.writeheader()
        writer.writerows(asdict(p) for p in players)

    log.info("Saved %d players -> %s", len(players), path)
    return path
