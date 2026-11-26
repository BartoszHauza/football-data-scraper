# ⚽ Football Data Scraper

[![tests](https://github.com/BartoszHauza/football-data-scraper/actions/workflows/tests.yml/badge.svg)](https://github.com/BartoszHauza/football-data-scraper/actions/workflows/tests.yml)
![python](https://img.shields.io/badge/python-3.10%2B-blue)
![selenium](https://img.shields.io/badge/selenium-undetected--chromedriver-43B02A)
![pandas](https://img.shields.io/badge/analysis-pandas%20%2B%20matplotlib-150458)

A data pipeline that collects **player statistics for the top 6 European leagues** from
[Transfermarkt](https://www.transfermarkt.com) and saves them as clean **CSV files**, ready for
analysis in pandas, Excel or Power BI.

> One run covers ~110 clubs and ~4,000 players per season. The current dataset holds
> **8,000+ player-season records** (2020/21 and 2024/25).

<p align="center">
  <img src="docs/img/top_contributors.png" width="85%" alt="Top 15 goal contributors 2024/25">
</p>

---

## Highlights

- **Gets past AWS WAF bot protection.** Real Chrome via `undetected-chromedriver`, a persistent
  browser profile that keeps the verification cookie, and human-like scrolling and random delays.
- **Runs on a headless server.** Chrome runs on a virtual **Xvfb** display instead of
  `--headless` mode, which is easier for bots to be detected in. Works over SSH, from cron, or in the background.
- **Configuration instead of code changes.** Leagues are defined declaratively, so adding a league is
  one line. Credentials live in `.env`, not in code.
- **Fault-tolerant.** Failures are isolated per club: one broken page is logged and skipped
  without stopping a multi-hour run.
- **Snapshot history.** Every run writes new timestamped CSV files and never overwrites old ones,
  so stats can be compared over time.
- **Tested.** The HTML parser is pure (no browser needed) and covered by `pytest` with HTML
  fixtures. CI runs on every push.

## Architecture

```mermaid
flowchart LR
    CLI["CLI<br/>__main__.py"] --> P["pipeline.py<br/>orchestration"]
    P --> B["browser.py<br/>Chrome + Xvfb + WAF"]
    B -->|HTML| PR["parser.py<br/>BeautifulSoup"]
    PR -->|Club / Player| P
    P --> CSV[("CSV<br/>data/")]
    L["leagues.py<br/>league config"] -.-> P
```

```
for each season → for each league:
    league page ──► list of clubs
    for each club:
        club stats page ──► players
    all players of the league ──► CSV file
```

| Module | Responsibility |
|---|---|
| [`football_scraper/__main__.py`](football_scraper/__main__.py) | Command-line interface, logging setup |
| [`football_scraper/pipeline.py`](football_scraper/pipeline.py) | Orchestrates seasons → leagues → clubs, error isolation |
| [`football_scraper/browser.py`](football_scraper/browser.py) | Chrome lifecycle, Xvfb, WAF handling, rate limiting |
| [`football_scraper/parser.py`](football_scraper/parser.py) | HTML → `Club` / `Player` objects (pure, unit-tested) |
| [`football_scraper/leagues.py`](football_scraper/leagues.py) | League definitions and URL builders |
| [`football_scraper/csv_writer.py`](football_scraper/csv_writer.py) | CSV export, one file per league and season |
| [`scripts/analyze.py`](scripts/analyze.py) | Generates the charts in this README |

## Data

Each row is one player in one club in one season:

| name | club | position | age | nationality | games | goals | assists | minutes_played | season | league |
|---|---|---|---|---|---|---|---|---|---|---|
| Erling Haaland | Manchester City | Centre-Forward | 23 | Norway | 48 | 34 | 5 | 4,043 | 2024/2025 | Premier League |

Full column list: `name, club, short_name, shirt_number, position, age, nationality, in_squad,
games, goals, assists, minutes_played, season, date, league`. See the
[sample file](data/sample/Premier_League_2024_2025_sample.csv).

Leagues: Premier League · La Liga · Bundesliga · Serie A · Ligue 1 · Liga Portugal

<p align="center">
  <img src="docs/img/foreign_minutes.png" width="85%" alt="Share of minutes played by foreign players">
</p>

## Getting started

**Requirements:** Python 3.10+, Google Chrome, Xvfb (`sudo apt install xvfb`).

```bash
git clone https://github.com/BartoszHauza/football-data-scraper.git
cd football-data-scraper
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # optional: custom Chrome profile location
```

**First run:** open Chrome on the real screen once and solve the human verification. The cookie is
saved in the Chrome profile and later runs go through automatically.

```bash
python -m football_scraper --current --test --headed
```

## Usage

```bash
python -m football_scraper --current                       # current season, all leagues
python -m football_scraper --year 2024                     # season 2024/2025
python -m football_scraper --years 2020 2024               # several seasons
python -m football_scraper --current --league serie_a      # selected leagues only
python -m football_scraper --current --test               # 2 clubs per league
./scripts/run_background.sh --current                      # background run (SSH / server)
```

| Flag | Meaning |
|---|---|
| `--current` / `--year Y` / `--years Y…` | Season(s) to scrape. The current season is detected from the date (it switches in August). |
| `--league KEY…` | Limit to selected leagues |
| `--test` | Only 2 clubs per league. Output goes to `data/test/` |
| `--headed` | Visible Chrome. Waits for you to solve the verification by hand |
| `-v` | Debug logging |

The exit code is non-zero if any club failed, so cron and monitoring can detect it.

## Development

```bash
pip install -r requirements-dev.txt
pytest                      # unit tests (no browser / network needed)
python scripts/analyze.py   # regenerate charts from data/*.csv
```

## Possible extensions

- Track transfers by comparing snapshots between runs
- Load the CSV files into a database (SQLite / PostgreSQL) and build a clean SQL model on top
- Schedule weekly runs with cron or systemd timers
- Build a Power BI / Streamlit dashboard on top of the data

## Disclaimer

This project is for educational and personal use. Data belongs to Transfermarkt. Respect their
terms of use and keep the request rate low (the scraper waits 11-16 s between pages by default).
Scraped datasets are not included in this repository, except for a small sample.
