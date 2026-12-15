"""
Output files - every batch of records is written twice:

* Parquet - the format for the data platform (ADLS / Databricks). Column
  types come from an explicit schema below, never inferred from the data, so
  every file of a dataset has exactly the same schema. Missing values stay
  NULL.
* CSV     - the same rows as plain text, to look at in Excel or an editor.

Layout (one folder per scrape day, one file per league + season):

    data/parquet/player_stats/2026-12-15/premier_league_2026_2027_1756.parquet
    data/csv/player_stats/2026-12-15/premier_league_2026_2027_1756.csv

The time in the file name means a rerun never overwrites an earlier snapshot.
Only `data/parquet/` is meant to be uploaded to the data lake.
"""

import csv
import logging
from dataclasses import asdict, fields
from datetime import datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from .models import Player, PlayerValue

log = logging.getLogger(__name__)

SCHEMAS: dict[type, pa.Schema] = {
    Player: pa.schema([
        pa.field("player_id", pa.int64(), nullable=False),
        pa.field("name", pa.string(), nullable=False),
        pa.field("club", pa.string(), nullable=False),
        pa.field("short_name", pa.string()),
        pa.field("shirt_number", pa.int32()),
        pa.field("position", pa.string()),
        pa.field("age", pa.int32()),
        pa.field("nationality", pa.string()),
        pa.field("in_squad", pa.int32()),
        pa.field("games", pa.int32()),
        pa.field("goals", pa.int32()),
        pa.field("assists", pa.int32()),
        pa.field("minutes_played", pa.int32()),
        pa.field("season", pa.string(), nullable=False),
        pa.field("scraped_date", pa.date32(), nullable=False),
        pa.field("league", pa.string(), nullable=False),
    ]),
    PlayerValue: pa.schema([
        pa.field("player_id", pa.int64(), nullable=False),
        pa.field("name", pa.string(), nullable=False),
        pa.field("club", pa.string(), nullable=False),
        pa.field("position", pa.string()),
        pa.field("date_of_birth", pa.date32()),
        pa.field("age", pa.int32()),
        pa.field("nationality", pa.string()),
        pa.field("height_cm", pa.int32()),
        pa.field("foot", pa.string()),
        pa.field("joined", pa.date32()),
        pa.field("signed_from", pa.string()),
        pa.field("contract_until", pa.date32()),
        pa.field("market_value_eur", pa.int64()),
        pa.field("season", pa.string(), nullable=False),
        pa.field("scraped_date", pa.date32(), nullable=False),
        pa.field("league", pa.string(), nullable=False),
    ]),
}


def build_stem(league_key: str, year: int, run_at: datetime) -> str:
    """'premier_league', 2024 -> 'premier_league_2024_2025_1756'."""
    return f"{league_key}_{year}_{year + 1}_{run_at:%H%M}"


def save(records: list, dataset: str, league_key: str, year: int,
         run_at: datetime, output_dir: Path) -> list[Path]:
    """Write `records` as Parquet and CSV. Returns the written paths."""
    if not records:
        return []

    model = type(records[0])
    stem = build_stem(league_key, year, run_at)
    day = f"{run_at:%Y-%m-%d}"
    rows = [asdict(r) for r in records]

    parquet_path = output_dir / "parquet" / dataset / day / f"{stem}.parquet"
    parquet_path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(rows, schema=SCHEMAS[model]), parquet_path)

    csv_path = output_dir / "csv" / dataset / day / f"{stem}.csv"
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    # utf-8-sig writes a BOM so Excel shows accented names (Martínez, Ødegaard) correctly.
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=[field.name for field in fields(model)])
        writer.writeheader()
        writer.writerows(rows)

    log.info("Saved %d rows -> %s (+ .csv)", len(records), parquet_path)
    return [parquet_path, csv_path]
