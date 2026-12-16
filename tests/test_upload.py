from pathlib import Path

from azure.core import MatchConditions
from azure.core.exceptions import ResourceExistsError

from football_scraper.upload import find_files, remote_path, upload_files


class FakeFile:
    def __init__(self, lake, path):
        self.lake, self.path = lake, path

    def create_file(self, match_condition):
        assert match_condition == MatchConditions.IfMissing
        if self.path in self.lake:
            raise ResourceExistsError("exists")
        self.lake[self.path] = b""

    def append_data(self, data, offset, length):
        self.pending = data[:length]

    def flush_data(self, length):
        self.lake[self.path] = self.pending[:length]

    def get_file_properties(self):
        return type("Props", (), {"size": len(self.lake[self.path])})()


class FakeFileSystem:
    def __init__(self, lake):
        self.lake = lake

    def get_file_client(self, path):
        return FakeFile(self.lake, path)


def make_files(root: Path) -> list[Path]:
    a = root / "player_stats" / "2026-12-15" / "premier_league_2026_2027_1756.parquet"
    b = root / "market_values" / "2026-12-15" / "serie_a_2026_2027_1800.parquet"
    for f in (a, b):
        f.parent.mkdir(parents=True)
        f.write_bytes(b"PAR1" + f.name.encode())
    (root / "notes.txt").write_text("ignored")
    return [a, b]


def test_remote_path(tmp_path):
    f = tmp_path / "player_stats" / "2026-12-15" / "x.parquet"
    assert remote_path(f, tmp_path, "transfermarkt/test") == "transfermarkt/test/player_stats/2026-12-15/x.parquet"


def test_find_files_only_parquet(tmp_path):
    make_files(tmp_path)
    assert [f.suffix for f in find_files(tmp_path)] == [".parquet", ".parquet"]
    assert find_files(tmp_path / "missing") == []


def test_upload_is_idempotent(tmp_path):
    files = make_files(tmp_path)
    lake = {}
    first = upload_files(FakeFileSystem(lake), files, tmp_path, "transfermarkt")
    assert len(first.uploaded) == 2 and not first.skipped and not first.failed
    assert "transfermarkt/player_stats/2026-12-15/premier_league_2026_2027_1756.parquet" in lake

    second = upload_files(FakeFileSystem(lake), files, tmp_path, "transfermarkt")
    assert not second.uploaded and len(second.skipped) == 2


def test_one_failure_does_not_stop_others(tmp_path):
    files = make_files(tmp_path)
    lake = {}
    broken = FakeFileSystem(lake)
    original = broken.get_file_client

    def get_file_client(path):
        if "market_values" in path:
            raise ConnectionError("network down")
        return original(path)

    broken.get_file_client = get_file_client
    stats = upload_files(broken, files, tmp_path, "transfermarkt")
    assert len(stats.uploaded) == 1 and len(stats.failed) == 1
