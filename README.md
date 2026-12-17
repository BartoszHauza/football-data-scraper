# ⚽ Football Data Scraper

[![tests](https://github.com/BartoszHauza/football-data-scraper/actions/workflows/tests.yml/badge.svg)](https://github.com/BartoszHauza/football-data-scraper/actions/workflows/tests.yml)
![python](https://img.shields.io/badge/python-3.10%2B-blue)
![selenium](https://img.shields.io/badge/selenium-undetected--chromedriver-43B02A)

Collects player statistics and market values for the **top 6 European leagues** from
[Transfermarkt](https://www.transfermarkt.com) and saves them as Parquet (for the data lake) and CSV files.

**Leagues:** Premier League · La Liga · Bundesliga · Serie A · Ligue 1 · Liga Portugal

## Example output

A test run (2 clubs per league, season 2026/27) gives 407 players from 12 clubs. The full output is in
[`data/sample/sample_2026_2027.csv`](data/sample/sample_2026_2027.csv).

| name | club | position | age | games | goals | assists | minutes | league |
|---|---|---|---|---|---|---|---|---|
| Lamine Yamal | FC Barcelona | Right Winger | 19 | 17 | 13 | 13 | 1445 | La Liga |
| Kylian Mbappé | Real Madrid | Centre-Forward | 27 | 18 | 19 | 5 | 1613 | La Liga |
| Vangelis Pavlidis | SL Benfica | Centre-Forward | 28 | 21 | 19 | 4 | 1480 | Liga Portugal |
| Harry Kane | FC Bayern Munich | Centre-Forward | 33 | 16 | 10 | 10 | 1272 | Bundesliga |

Each row also has `shirt_number`, `nationality`, `in_squad`, `season` and `date` (the day it was scraped).

## Jobs

| Job | Page per club | Output dataset | Columns |
|---|---|---|---|
| `stats` | performance data | `player_stats` | games, goals, assists, minutes… |
| `values` | detailed squad | `market_values` | market value (€), height, foot, joined, signed from, contract until… |

Both datasets have `player_id` (the Transfermarkt id), so they can be joined. Every run writes one file per league
and season, in both formats:

```
data/parquet/<dataset>/<scrape day>/<league>_<season>_<HHMM>.parquet   # typed schema, NULL = missing
data/csv/<dataset>/<scrape day>/<league>_<season>_<HHMM>.csv           # same rows, for a quick look
```

## How it works

```mermaid
flowchart LR
    A[League page] -->|clubs| B[Club page<br/>stats / squad]
    B -->|HTML| C[Parser]
    C -->|rows| D[(Parquet + CSV<br/>per league)]
    D -->|Parquet| E[(ADLS Gen2<br/>data lake)]
```

- **Bot protection.** Transfermarkt is behind AWS WAF. The scraper uses a real Chrome browser
  (`undetected-chromedriver`) with a saved profile that keeps the verification cookie. It also
  scrolls the page and waits a random 11-16 s between pages.
- **Runs on a server.** Chrome runs on a virtual **Xvfb** display instead of `--headless` mode, which bot
  protection detects more easily. This works over SSH and from cron.
- **Fault-tolerant.** If one club fails, the scraper logs the error and continues with the next club.
- **Tested.** The parser takes HTML and returns data, without opening a browser. It is tested with `pytest` on
  saved HTML, and CI runs the tests on every push.

| Module | Role |
|---|---|
| [`browser.py`](football_scraper/browser.py) | Chrome + Xvfb, WAF handling, rate limiting |
| [`parser.py`](football_scraper/parser.py) | HTML → `Club` / `Player` / `PlayerValue` objects |
| [`pipeline.py`](football_scraper/pipeline.py) | Job definitions, seasons → leagues → clubs loop |
| [`leagues.py`](football_scraper/leagues.py) | League config and URLs (adding a league = one line) |
| [`writer.py`](football_scraper/writer.py) | Parquet schemas, Parquet + CSV output |
| [`upload.py`](football_scraper/upload.py) | Parquet files → Azure Data Lake Storage Gen2 |

## Usage

Requires Python 3.10+, Google Chrome and Xvfb (`sudo apt install xvfb`).

```bash
git clone https://github.com/BartoszHauza/football-data-scraper.git
cd football-data-scraper
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt

python -m football_scraper stats --current --test --headed   # first run: solve the verification once
python -m football_scraper stats --current                   # current season, all leagues
python -m football_scraper values --current                  # market values, all leagues
python -m football_scraper stats --years 2020 2024           # specific seasons
python -m football_scraper values --current --league serie_a # selected leagues
```

`--test` scrapes only 2 clubs per league into `data/test/`. Run `python -m football_scraper --help` to see all options.

### Historical backfill

```bash
./scripts/backfill.sh stats 1999 2025    # player stats for every closed season, oldest first
```

It runs one season at a time and uploads each one to the data lake when it is done. If the verification cookie
expires, the backfill stops. Refresh the session and start the same command again: leagues already finished are
skipped (`--skip-done`, which checks the markers in `data/_done/`). Market values are collected only for the current
season, through cron.

### Data lake (ADLS Gen2)

`python -m football_scraper.upload` copies `data/parquet/` to an Azure Data Lake Storage Gen2 container with the
same folder layout, under `transfermarkt/` (with `--test`, `data/test/parquet/` goes to `transfermarkt/test/`).

- **No account key in the project.** It authenticates with a SAS token scoped to one container. The token has an
  expiry date and can be revoked. Settings are in `.env`, see `.env.example`.
- **Idempotent.** A file is created only if it is not in the lake yet, so reruns never overwrite a snapshot,
  and the size of every uploaded file is checked.
- `--dry-run` lists what would be uploaded. Failed uploads send a notification like failed scrapes.
- `--prune-days N` cleans up the scraper machine after a fully successful upload: local Parquet files older than
  N days, and their CSV copies, are deleted, but only if the lake holds them with the same size.
  `data/_done/` is never touched.

### Scheduling

[`scripts/run_job.sh`](scripts/run_job.sh) runs one job, uploads its Parquet files to the data lake and returns
the job's exit code (`3` if only the upload failed). It prunes local files older than 4 days that are in the lake
(`PRUNE_DAYS=0` turns that off), so the machine keeps only the latest snapshot. A lock makes jobs wait for each
other, because both use the same Chrome profile. Example `crontab -e`:

```cron
# stats every Monday at 04:00, market values on the 1st of every month at 06:00
0 4 * * 1  /path/to/football-data-scraper/scripts/run_job.sh stats --current  >> /path/to/logs/cron.log 2>&1
0 6 1 * *  /path/to/football-data-scraper/scripts/run_job.sh values --current >> /path/to/logs/cron.log 2>&1
```

Exit codes: `0` OK, `1` some clubs failed, `2` the verification cookie expired. On `2` the run stops at once
instead of timing out on every club. A failed run sends a notification through [ntfy](https://ntfy.sh), as a phone push and/or forwarded
e-mail, with no account or password (settings in `.env`, see `.env.example`; test with
`python -m football_scraper.notify`). After a "session expired" message, run
`./scripts/refresh_session.sh stats --current` at the computer. It opens Chrome for the verification and then
reruns the job.
Tests: `pip install -r requirements-dev.txt && pytest`.

## Disclaimer

This is an educational project. The data belongs to Transfermarkt, so respect its terms of use.
