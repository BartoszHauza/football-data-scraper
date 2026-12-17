"""
Upload the Parquet files to Azure Data Lake Storage Gen2 (ADLS2).

The local folder layout is kept 1:1 under a root folder in the container:

    data/parquet/player_stats/2026-12-15/premier_league_2026_2027_1756.parquet
      -> <container>/transfermarkt/player_stats/2026-12-15/premier_league_2026_2027_1756.parquet

    data/test/parquet/...  (--test)
      -> <container>/transfermarkt/test/...

Authentication is a SAS token scoped to the container (no account key, no
password): it has an expiry date and can be revoked any time. Settings live in
.env, see .env.example.

The upload is idempotent: files already in the lake are skipped, never
overwritten (every file name carries the scrape time, so a new snapshot always
has a new name). Running it twice, or after a partly failed run, is safe.

    python -m football_scraper.upload            # data/parquet/ -> lake
    python -m football_scraper.upload --test     # data/test/parquet/ -> lake/test/
    python -m football_scraper.upload --dry-run  # only list what would be sent
    python -m football_scraper.upload --prune-days 4   # then delete local copies

Pruning keeps the scraper machine from piling up a second copy of the lake.
After a fully successful upload, every local Parquet file older than N days
is deleted - but only if the lake holds it with the same size - together with
its CSV twin (data/csv/..., same name). Anything not confirmed in the lake
stays. data/_done/ (backfill progress markers) is never touched.
"""

import argparse
import logging
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from . import config
from .notify import send_notification

log = logging.getLogger(__name__)


@dataclass
class UploadStats:
    uploaded: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)   # already in the lake
    failed: list[str] = field(default_factory=list)


def is_configured() -> bool:
    return all((config.ADLS_ACCOUNT, config.ADLS_CONTAINER, config.ADLS_SAS_TOKEN))


def remote_path(local_file: Path, local_root: Path, remote_root: str) -> str:
    """data/parquet/a/b.parquet, data/parquet, 'transfermarkt' -> 'transfermarkt/a/b.parquet'."""
    relative = local_file.relative_to(local_root).as_posix()
    return str(PurePosixPath(remote_root) / relative)


def find_files(local_root: Path) -> list[Path]:
    return sorted(local_root.rglob("*.parquet")) if local_root.is_dir() else []


def connect():
    """Client for the configured container (Azure calls it a 'file system')."""
    # Imported here so the scraper itself does not need the Azure SDK.
    from azure.storage.filedatalake import DataLakeServiceClient

    service = DataLakeServiceClient(
        account_url=f"https://{config.ADLS_ACCOUNT}.dfs.core.windows.net",
        credential=config.ADLS_SAS_TOKEN.lstrip("?"),
    )
    return service.get_file_system_client(config.ADLS_CONTAINER)


def upload_files(file_system, files: list[Path], local_root: Path, remote_root: str) -> UploadStats:
    """Upload `files`; one failed file does not stop the others."""
    from azure.core import MatchConditions
    from azure.core.exceptions import ResourceExistsError

    stats = UploadStats()
    for local_file in files:
        target = remote_path(local_file, local_root, remote_root)
        try:
            client = file_system.get_file_client(target)
            # IfMissing: the service creates the file only if it does not exist yet
            # (ResourceExistsError otherwise), so nothing is ever overwritten.
            # Parent folders are created automatically.
            client.create_file(match_condition=MatchConditions.IfMissing)
            data = local_file.read_bytes()   # files are small (< 1 MB)
            client.append_data(data, offset=0, length=len(data))
            client.flush_data(len(data))     # commit the appended bytes
            # Check the lake really holds the whole file.
            remote_size = client.get_file_properties().size
            if remote_size != local_file.stat().st_size:
                raise OSError(f"size mismatch: local {local_file.stat().st_size} B, lake {remote_size} B")
        except ResourceExistsError:
            stats.skipped.append(target)
            log.debug("Already in the lake: %s", target)
            continue
        except Exception as exc:
            stats.failed.append(f"{target}: {exc}")
            log.error("Upload failed: %s - %s", target, exc)
            continue
        stats.uploaded.append(target)
        log.info("Uploaded %s", target)
    return stats


@dataclass
class PruneStats:
    deleted: list[str] = field(default_factory=list)
    kept: list[str] = field(default_factory=list)   # too new, or not confirmed in the lake


def csv_twin(parquet_file: Path, parquet_root: Path) -> Path:
    """data/parquet/a/b.parquet -> data/csv/a/b.csv (the writer's layout)."""
    relative = parquet_file.relative_to(parquet_root).with_suffix(".csv")
    return parquet_root.parent / "csv" / relative


def in_lake(file_system, target: str, size: int) -> bool:
    try:
        return file_system.get_file_client(target).get_file_properties().size == size
    except Exception:   # not found, no access, network - all mean "not confirmed"
        return False


def remove_empty_dirs(root: Path) -> None:
    if not root.is_dir():
        return
    for folder in sorted((d for d in root.rglob("*") if d.is_dir()), reverse=True):
        if not any(folder.iterdir()):
            folder.rmdir()


def prune_files(file_system, files: list[Path], local_root: Path, remote_root: str,
                older_than_days: float, now: float | None = None) -> PruneStats:
    """Delete local files older than `older_than_days` that the lake holds in full."""
    cutoff = (now if now is not None else time.time()) - older_than_days * 86400
    stats = PruneStats()
    for local_file in files:
        if local_file.stat().st_mtime > cutoff:
            stats.kept.append(str(local_file))
            continue
        target = remote_path(local_file, local_root, remote_root)
        if not in_lake(file_system, target, local_file.stat().st_size):
            stats.kept.append(str(local_file))
            log.warning("Not confirmed in the lake, keeping: %s", local_file)
            continue
        local_file.unlink()
        csv_twin(local_file, local_root).unlink(missing_ok=True)
        stats.deleted.append(target)
        log.debug("Pruned local copy of %s", target)
    remove_empty_dirs(local_root)
    remove_empty_dirs(local_root.parent / "csv")
    return stats


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m football_scraper.upload",
                                     description="Upload Parquet files to ADLS Gen2.")
    parser.add_argument("--test", action="store_true",
                        help="upload data/test/parquet/ to <root>/test/ instead")
    parser.add_argument("--dry-run", action="store_true", help="only list the files")
    parser.add_argument("--prune-days", type=float, metavar="N",
                        help="after a successful upload, delete local Parquet + CSV files "
                             "older than N days that are confirmed in the lake")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
                        datefmt="%H:%M:%S")
    for noisy in ("azure", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    local_root = (config.TEST_DATA_DIR if args.test else config.DATA_DIR) / "parquet"
    remote_root = config.ADLS_ROOT + ("/test" if args.test else "")
    files = find_files(local_root)
    log.info("%d Parquet file(s) in %s -> %s/%s", len(files), local_root,
             config.ADLS_CONTAINER or "<container>", remote_root)

    if args.dry_run:
        for f in files:
            print(remote_path(f, local_root, remote_root))
        return 0
    if not is_configured():
        log.error("ADLS not configured: set ADLS_ACCOUNT, ADLS_CONTAINER and ADLS_SAS_TOKEN in .env")
        return 1

    try:
        file_system = connect()
        stats = upload_files(file_system, files, local_root, remote_root)
    except Exception as exc:
        log.exception("Upload crashed")
        send_notification(f"ADLS upload crashed: {type(exc).__name__}", str(exc))
        return 1

    log.info("Done. Uploaded: %d, already there: %d, failed: %d",
             len(stats.uploaded), len(stats.skipped), len(stats.failed))
    if stats.failed:
        send_notification(f"{len(stats.failed)} file(s) not uploaded to ADLS",
                          "\n".join(stats.failed))
        return 1

    if args.prune_days is not None:
        try:
            pruned = prune_files(file_system, files, local_root, remote_root, args.prune_days)
        except Exception:
            # The upload itself succeeded; a failed cleanup only leaves files behind.
            log.exception("Pruning local files failed")
        else:
            log.info("Pruned %d local file(s) older than %g days (and their CSVs), kept %d",
                     len(pruned.deleted), args.prune_days, len(pruned.kept))
    return 0


if __name__ == "__main__":
    sys.exit(main())
