"""Upload local vendor files to an internal stage and COPY them into RAW tables.

Idempotent: PUT skips files already staged (same name) and COPY skips files
already loaded (Snowflake load metadata), so re-runs only pick up new files.
Use full_refresh() after regenerating data with different parameters.
"""

from __future__ import annotations

import logging
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from snowflake.connector import SnowflakeConnection

from .feeds import FILE_FORMATS, STAGE, Feed

log = logging.getLogger(__name__)


@dataclass
class FeedResult:
    table: str
    uploaded: int = 0
    skipped: int = 0
    files_loaded: int = 0
    rows_loaded: int = 0
    errors: list[str] = field(default_factory=list)


def _rows(cur) -> list[dict]:
    cols = [d[0].lower() for d in cur.description]
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]


def setup(conn: SnowflakeConnection, feeds: list[Feed]) -> None:
    with conn.cursor() as cur:
        for name, opts in FILE_FORMATS.items():
            cur.execute(f"create file format if not exists {name} {opts}")
        cur.execute(
            f"create stage if not exists {STAGE} "
            "comment = 'Landing zone for vendor POS feed files'"
        )
        for feed in feeds:
            cur.execute(feed.ddl())


def full_refresh(conn: SnowflakeConnection, feeds: list[Feed]) -> None:
    with conn.cursor() as cur:
        for feed in feeds:
            log.info(
                "full refresh: clearing @%s/%s and %s", STAGE, feed.subdir, feed.table
            )
            cur.execute(f"remove @{STAGE}/{feed.subdir}/")
            cur.execute(
                f"truncate table if exists {feed.table}"
            )  # also resets load metadata


def _put_dir(
    conn: SnowflakeConnection, root: Path, local_dir: Path, glob: str, parallel: int
) -> Counter:
    stage_path = local_dir.relative_to(root).as_posix()
    src = (local_dir.resolve() / glob).as_posix()
    with conn.cursor() as cur:
        cur.execute(
            f"put 'file://{src}' @{STAGE}/{stage_path}/ "
            f"auto_compress = true overwrite = false parallel = {parallel}"
        )
        return Counter(r["status"] for r in _rows(cur))


def upload(
    conn: SnowflakeConnection,
    feed: Feed,
    root: Path,
    result: FeedResult,
    workers: int = 8,
) -> None:
    dirs = feed.local_dirs(root)
    log.info("%s: uploading %d directories", feed.table, len(dirs))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for counts in pool.map(
            lambda d: _put_dir(conn, root, d, feed.file_glob, 4), dirs
        ):
            result.uploaded += counts.get("UPLOADED", 0)
            result.skipped += counts.get("SKIPPED", 0)


def copy(conn: SnowflakeConnection, feed: Feed, result: FeedResult) -> None:
    with conn.cursor() as cur:
        cur.execute(feed.copy_sql())
        for row in _rows(cur):
            if "file" not in row:  # "Copy executed with 0 files processed."
                continue
            if row["status"] in ("LOADED", "PARTIALLY_LOADED"):
                result.files_loaded += 1
                result.rows_loaded += row["rows_loaded"]
            if row["status"] != "LOADED":
                result.errors.append(
                    f"{row['file']}: {row['status']} {row.get('first_error')}"
                )


def load(
    conn: SnowflakeConnection,
    feeds: list[Feed],
    root: Path,
    *,
    refresh: bool = False,
    workers: int = 8,
) -> list[FeedResult]:
    setup(conn, feeds)
    if refresh:
        full_refresh(conn, feeds)
    results = []
    for feed in feeds:
        result = FeedResult(feed.table)
        if feed.prepare:
            feed.prepare(root)
        upload(conn, feed, root, result, workers=workers)
        copy(conn, feed, result)
        log.info(
            "%s: %d uploaded, %d skipped, %d files / %d rows loaded",
            feed.table,
            result.uploaded,
            result.skipped,
            result.files_loaded,
            result.rows_loaded,
        )
        results.append(result)
    return results


def table_counts(
    conn: SnowflakeConnection, feeds: list[Feed]
) -> dict[str, tuple[int, int]]:
    """table -> (rows, distinct files)"""
    out = {}
    with conn.cursor() as cur:
        for feed in feeds:
            cur.execute(
                f"select count(*), count(distinct _file_name) from {feed.table}"
            )
            out[feed.table] = cur.fetchone()
    return out
