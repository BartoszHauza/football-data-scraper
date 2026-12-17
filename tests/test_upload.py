from pathlib import Path

from azure.core import MatchConditions
from azure.core.exceptions import ResourceExistsError

import os
import time

from football_scraper.upload import csv_twin, find_files, prune_files, remote_path, upload_files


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
        if self.path not in self.lake:
            raise FileNotFoundError(self.path)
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


def with_csv_twins(parquet_root: Path, files: list[Path]) -> list[Path]:
    twins = [csv_twin(f, parquet_root) for f in files]
    for c in twins:
        c.parent.mkdir(parents=True, exist_ok=True)
        c.write_text("csv")
    return twins


def age(path: Path, days: float) -> None:
    old = time.time() - days * 86400
    os.utime(path, (old, old))


def test_csv_twin(tmp_path):
    f = tmp_path / "parquet" / "player_stats" / "2026-12-15" / "x_1756.parquet"
    assert csv_twin(f, tmp_path / "parquet") == tmp_path / "csv" / "player_stats" / "2026-12-15" / "x_1756.csv"


def test_prune_deletes_only_old_files_confirmed_in_lake(tmp_path):
    root = tmp_path / "parquet"
    old_ok, new = make_files(root)
    old_missing = root / "player_stats" / "2026-12-08" / "la_liga_2026_2027_0400.parquet"
    old_missing.parent.mkdir(parents=True)
    old_missing.write_bytes(b"PAR1")
    twins = with_csv_twins(root, [old_ok, new, old_missing])

    lake = {}
    upload_files(FakeFileSystem(lake), [old_ok, new], root, "transfermarkt")   # old_missing never uploaded
    for f in (old_ok, old_missing):
        age(f, 7)

    stats = prune_files(FakeFileSystem(lake), [old_ok, new, old_missing], root, "transfermarkt", 4)

    assert len(stats.deleted) == 1 and len(stats.kept) == 2
    assert not old_ok.exists() and not twins[0].exists()
    assert not old_ok.parent.exists() and not twins[0].parent.exists()   # empty folders removed
    assert new.exists() and twins[1].exists()                    # too new
    assert old_missing.exists() and twins[2].exists()            # not in the lake


def test_prune_keeps_file_with_size_mismatch(tmp_path):
    root = tmp_path / "parquet"
    files = make_files(root)
    lake = {}
    upload_files(FakeFileSystem(lake), files, root, "transfermarkt")
    lake[remote_path(files[0], root, "transfermarkt")] = b"truncated"
    for f in files:
        age(f, 7)

    stats = prune_files(FakeFileSystem(lake), files, root, "transfermarkt", 4)
    assert files[0].exists() and not files[1].exists()
    assert len(stats.deleted) == 1
