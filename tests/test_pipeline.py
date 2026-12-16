import csv
from dataclasses import fields
from datetime import date, datetime

import pyarrow.parquet as pq
import pytest

from football_scraper.__main__ import parse_args
from football_scraper.leagues import LEAGUES, club_squad_url, club_stats_url
from football_scraper.models import Player, PlayerValue
from football_scraper.pipeline import JOBS, current_season_year
from football_scraper.writer import SCHEMAS, build_stem, save

RUN_AT = datetime(2026, 12, 15, 17, 56)

PALMER = Player(568177, "Cole Palmer", "Chelsea FC", "CHE", 20, "Attacking Midfield", 23,
                "England", 52, 45, 18, 14, 3715, "2024/2025", date(2026, 4, 23), "Premier League")
NO_VALUE = PlayerValue(999, "Unknown Player", "Chelsea FC", "Goalkeeper", None, None, "",
                       None, None, None, None, None, None, "2026/2027", date(2026, 12, 15),
                       "Premier League")


@pytest.mark.parametrize("today, expected", [
    (date(2026, 4, 16), 2025),   # spring -> season started last year
    (date(2026, 7, 31), 2025),
    (date(2026, 8, 1), 2026),    # August -> new season
    (date(2026, 12, 1), 2026),
])
def test_current_season_year(today, expected):
    assert current_season_year(today) == expected


def test_urls():
    assert LEAGUES["serie_a"].clubs_url(2024) == (
        "https://www.transfermarkt.com/serie-a/startseite/wettbewerb/IT1/saison_id/2024"
    )
    assert club_stats_url("631", 2020) == (
        "https://www.transfermarkt.com/a/leistungsdaten/verein/631/saison_id/2020/plus/1"
    )
    assert club_squad_url("631", 2026) == (
        "https://www.transfermarkt.com/a/kader/verein/631/saison_id/2026/plus/1"
    )


@pytest.mark.parametrize("model", [Player, PlayerValue])
def test_parquet_schema_matches_model(model):
    # Guards against adding a field to the dataclass but forgetting the schema.
    assert SCHEMAS[model].names == [f.name for f in fields(model)]


def test_build_stem():
    assert build_stem("premier_league", 2024, RUN_AT) == "premier_league_2024_2025_1756"


def test_save_writes_parquet_and_csv(tmp_path):
    parquet_path, csv_path = save([PALMER], "player_stats", "premier_league", 2024, RUN_AT, tmp_path)

    assert parquet_path == (tmp_path / "parquet/player_stats/2026-12-15/"
                            "premier_league_2024_2025_1756.parquet")
    table = pq.read_table(parquet_path)
    assert table.schema == SCHEMAS[Player]
    row = table.to_pylist()[0]
    assert row["player_id"] == 568177
    assert row["minutes_played"] == 3715
    assert row["scraped_date"] == date(2026, 4, 23)

    assert csv_path == tmp_path / "csv/player_stats/2026-12-15/premier_league_2024_2025_1756.csv"
    with open(csv_path, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    assert rows[0]["name"] == "Cole Palmer"
    assert rows[0]["scraped_date"] == "2026-04-23"


def test_save_keeps_missing_values_as_null(tmp_path):
    parquet_path, csv_path = save([NO_VALUE], "market_values", "premier_league", 2026, RUN_AT, tmp_path)

    row = pq.read_table(parquet_path).to_pylist()[0]
    assert row["market_value_eur"] is None
    assert row["height_cm"] is None
    with open(csv_path, encoding="utf-8-sig") as f:
        assert next(csv.DictReader(f))["market_value_eur"] == ""


def test_save_skips_empty(tmp_path):
    assert save([], "player_stats", "premier_league", 2024, RUN_AT, tmp_path) == []
    assert not any(tmp_path.iterdir())


def test_cli_requires_a_job_and_a_season():
    with pytest.raises(SystemExit):
        parse_args([])
    with pytest.raises(SystemExit):
        parse_args(["stats"])


def test_cli_flags():
    args = parse_args(["values", "--years", "2020", "2024", "--league", "serie_a", "--test"])
    assert args.job == "values"
    assert args.years == [2020, 2024]
    assert args.league == ["serie_a"]
    assert args.test and not args.headed


def test_every_job_is_a_cli_command():
    for name in JOBS:
        assert parse_args([name, "--current"]).job == name


# --- run outcome: exit codes, e-mail report, stopping on expired session -----
from football_scraper import __main__ as cli, pipeline
from football_scraper.browser import SessionExpiredError
from football_scraper.models import Club
from football_scraper.pipeline import RunStats


def test_exit_codes():
    assert cli.exit_code(RunStats(succeeded=5)) == cli.EXIT_OK
    assert cli.exit_code(RunStats(succeeded=4, failed=1)) == cli.EXIT_FAILURES
    assert cli.exit_code(RunStats(session_expired=True)) == cli.EXIT_SESSION_EXPIRED


def test_failure_report_for_expired_session():
    stats = RunStats(succeeded=3, session_expired=True)
    subject, body = cli.failure_report(["stats", "--current"], stats, "logs/x.log")
    assert "session expired" in subject
    assert "refresh_session.sh stats --current" in body


def test_failure_report_lists_failures():
    stats = RunStats(succeeded=1)
    stats.add_failure("Serie A 2026/2027: Inter - boom")
    subject, body = cli.failure_report(["values", "--current"], stats, "logs/x.log")
    assert subject.startswith("1 failure")
    assert "Inter - boom" in body


class FakeBrowser:
    """Serves the club list, then one club page, then the WAF hits."""
    def __init__(self, *args, **kwargs):
        self.calls = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        pass

    def get_page(self, url):
        self.calls += 1
        if self.calls == 1:
            return "club list"
        if self.calls == 2:
            return "club page"
        raise SessionExpiredError("cookie expired")


def test_run_stops_on_expired_session_and_keeps_scraped_rows(monkeypatch, tmp_path):
    clubs = [Club(f"Club {i}", str(i), "CLU", "Serie A", "IT1") for i in range(5)]
    monkeypatch.setattr(pipeline, "BrowserSession", FakeBrowser)
    monkeypatch.setattr(pipeline, "parse_clubs", lambda html, league: clubs)
    monkeypatch.setattr(pipeline.config, "DATA_DIR", tmp_path)
    job = pipeline.Job("stats", "player_stats", club_stats_url,
                       lambda html, club, season, day: [PALMER], "test")

    stats = pipeline.run(job, [2026], [LEAGUES["serie_a"], LEAGUES["la_liga"]])

    assert stats.session_expired
    assert (stats.succeeded, stats.failed) == (1, 0)   # no pointless per-club timeouts
    saved = list((tmp_path / "parquet" / "player_stats").rglob("*.parquet"))
    assert [p.name.startswith("serie_a") for p in saved] == [True]   # La Liga never started


def test_notification_request(monkeypatch):
    from football_scraper import notify
    monkeypatch.setattr(notify.config, "NTFY_SERVER", "https://ntfy.example/")
    monkeypatch.setattr(notify.config, "NTFY_TOPIC", "secret-topic")
    monkeypatch.setattr(notify.config, "NOTIFY_EMAIL", "me@example.com")
    monkeypatch.setattr(notify.config, "NTFY_TOKEN", "tk_abc")

    req = notify.build_request("Session expired", "Zażółć gęślą jaźń")
    assert req.full_url == "https://ntfy.example/secret-topic"
    assert req.get_header("Email") == "me@example.com"
    assert req.get_header("Authorization") == "Bearer tk_abc"
    assert req.data.decode("utf-8") == "Zażółć gęślą jaźń"


def test_notification_disabled_without_topic(monkeypatch):
    from football_scraper import notify
    monkeypatch.setattr(notify.config, "NTFY_TOPIC", "")
    assert notify.send_notification("x", "y") is False


class WorkingBrowser(FakeBrowser):
    """Every page loads fine."""
    def get_page(self, url):
        self.calls += 1
        return "page"


def test_skip_done_resumes_after_expired_session(monkeypatch, tmp_path):
    clubs = [Club(f"Club {i}", str(i), "CLU", "Serie A", "IT1") for i in range(3)]
    monkeypatch.setattr(pipeline, "parse_clubs", lambda html, league: clubs)
    monkeypatch.setattr(pipeline.config, "DATA_DIR", tmp_path)
    job = pipeline.Job("stats", "player_stats", club_stats_url,
                       lambda html, club, season, day: [PALMER], "test")
    leagues = [LEAGUES["serie_a"], LEAGUES["la_liga"]]

    # A complete run marks both leagues done...
    monkeypatch.setattr(pipeline, "BrowserSession", WorkingBrowser)
    assert pipeline.run(job, [2005], leagues).succeeded == 6
    assert pipeline.done_marker(tmp_path, "player_stats", "serie_a", 2005).exists()

    # ...so a resumed run skips them without opening the browser.
    monkeypatch.setattr(pipeline, "BrowserSession", None)
    assert pipeline.run(job, [2005], leagues, skip_done=True).succeeded == 0


def test_interrupted_league_is_not_marked_done(monkeypatch, tmp_path):
    clubs = [Club(f"Club {i}", str(i), "CLU", "Serie A", "IT1") for i in range(5)]
    monkeypatch.setattr(pipeline, "BrowserSession", FakeBrowser)   # expires after one club
    monkeypatch.setattr(pipeline, "parse_clubs", lambda html, league: clubs)
    monkeypatch.setattr(pipeline.config, "DATA_DIR", tmp_path)
    job = pipeline.Job("stats", "player_stats", club_stats_url,
                       lambda html, club, season, day: [PALMER], "test")

    pipeline.run(job, [2005], [LEAGUES["serie_a"]])
    assert not pipeline.done_marker(tmp_path, "player_stats", "serie_a", 2005).exists()


def test_success_notification_is_tagged(monkeypatch):
    from football_scraper import notify
    monkeypatch.setattr(notify.config, "NTFY_TOPIC", "secret-topic")
    req = notify.build_request("Job finished", "ok", success=True)
    assert "white_check_mark" in req.get_header("Tags")
    assert "warning" in notify.build_request("Failed", "x").get_header("Tags")
