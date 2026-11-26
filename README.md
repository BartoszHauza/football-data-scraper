# ⚽ Football Data Scraper

[![tests](https://github.com/BartoszHauza/football-data-scraper/actions/workflows/tests.yml/badge.svg)](https://github.com/BartoszHauza/football-data-scraper/actions/workflows/tests.yml)
![python](https://img.shields.io/badge/python-3.10%2B-blue)
![selenium](https://img.shields.io/badge/selenium-undetected--chromedriver-43B02A)

Collects player statistics for the **top 6 European leagues** from
[Transfermarkt](https://www.transfermarkt.com) and saves them as CSV files.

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

## How it works

```mermaid
flowchart LR
    A[League page] -->|clubs| B[Club stats page]
    B -->|HTML| C[Parser]
    C -->|players| D[(CSV per league)]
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
| [`parser.py`](football_scraper/parser.py) | HTML → `Club` / `Player` objects |
| [`pipeline.py`](football_scraper/pipeline.py) | Seasons → leagues → clubs loop |
| [`leagues.py`](football_scraper/leagues.py) | League config (adding a league = one line) |
| [`csv_writer.py`](football_scraper/csv_writer.py) | One CSV per league and season |

## Usage

Requires Python 3.10+, Google Chrome and Xvfb (`sudo apt install xvfb`).

```bash
git clone https://github.com/BartoszHauza/football-data-scraper.git
cd football-data-scraper
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt

python -m football_scraper --current --test --headed   # first run: solve the verification once
python -m football_scraper --current                   # current season, all leagues
python -m football_scraper --years 2020 2024           # specific seasons
python -m football_scraper --current --league serie_a  # selected leagues
```

`--test` scrapes only 2 clubs per league. Run `python -m football_scraper --help` to see all options.
Tests: `pip install -r requirements-dev.txt && pytest`.

## Disclaimer

This is an educational project. The data belongs to Transfermarkt, so respect its terms of use.
