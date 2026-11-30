"""Prefect orchestration: generate (optional) -> load RAW per vendor -> dbt build.

The flow only wires together code that already exists (generate/, load/,
dbt/). Vendor loads run concurrently; dbt runs once every load succeeded.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from dbt.cli.main import dbtRunner
from dotenv import load_dotenv
from prefect import flow, get_run_logger, task

from ..generate import write_all
from ..generate.models import VENDORS
from ..generate.outputs import write_seeds, write_truth
from ..generate.world import WorldConfig, simulate
from ..load.connection import connect
from ..load.feeds import FEEDS
from ..load.loader import load

REPO_ROOT = Path(__file__).resolve().parents[3]
RAW_DIR = REPO_ROOT / "data" / "raw"
DBT_DIR = REPO_ROOT / "dbt"


@task(task_run_name="generate")
def generate(days: int, tickets_per_store_day: float, seed: int) -> int:
    """Simulate the world and rewrite every vendor's raw feed files."""
    logger = get_run_logger()
    for vendor in VENDORS:
        shutil.rmtree(RAW_DIR / vendor, ignore_errors=True)
    ds = simulate(
        WorldConfig(days=days, tickets_per_store_day=tickets_per_store_day, seed=seed)
    )
    write_seeds(ds, DBT_DIR / "seeds")
    write_truth(ds, REPO_ROOT / "data" / "truth")
    write_all(ds, RAW_DIR)
    logger.info(
        "Generated %s sales for %s customers",
        f"{len(ds.sales):,}",
        f"{len(ds.customers):,}",
    )
    return len(ds.sales)


@task(task_run_name="load_{vendor}", retries=2, retry_delay_seconds=30)
def load_vendor(vendor: str, full_refresh: bool) -> dict[str, int]:
    """Stage and COPY one vendor's files into RAW. Returns rows loaded per table."""
    logger = get_run_logger()
    feeds = [f for f in FEEDS if f.vendor == vendor]
    with connect(query_tag=f"prefect_load_{vendor}") as conn:
        results = load(conn, feeds, RAW_DIR, refresh=full_refresh)
    for r in results:
        logger.info(
            "%s: %d new files, %d new rows", r.table, r.files_loaded, r.rows_loaded
        )
        if r.errors:
            raise RuntimeError(
                f"{r.table}: {len(r.errors)} file errors, first: {r.errors[0]}"
            )
    return {r.table: r.rows_loaded for r in results}


@task(task_run_name="dbt_build")
def dbt_build(select: str | None = None) -> None:
    """Run `dbt build` (seeds, models, tests). Fails if any node fails."""
    logger = get_run_logger()
    args = ["build", "--project-dir", str(DBT_DIR), "--profiles-dir", str(DBT_DIR)]
    if select:
        args += ["--select", select]
    result = dbtRunner().invoke(args)
    if result.exception:
        raise result.exception
    statuses: dict[str, int] = {}
    for r in result.result:
        statuses[str(r.status)] = statuses.get(str(r.status), 0) + 1
    logger.info("dbt build results: %s", statuses)
    if not result.success:
        failed = [
            r.node.name for r in result.result if str(r.status) in ("error", "fail")
        ]
        raise RuntimeError(f"dbt build failed: {failed}")


@flow(name="pos-pipeline", log_prints=True)
def pos_pipeline(
    regenerate: bool = False,
    full_refresh: bool = False,
    vendors: list[str] | None = None,
    dbt_select: str | None = None,
    days: int = WorldConfig.days,
    tickets_per_store_day: float = WorldConfig.tickets_per_store_day,
    seed: int = WorldConfig.seed,
) -> None:
    """Generate (optional) -> load each vendor into RAW in parallel -> dbt build.

    regenerate     re-simulate and rewrite the local feed files first
    full_refresh   clear stage + RAW tables before loading (use after regenerate)
    vendors        limit loading to these vendors (default: all)
    dbt_select     dbt node selection, e.g. "marts" (default: everything)
    """
    load_dotenv(REPO_ROOT / ".env")  # Snowflake + dbt settings

    upstream = []
    if regenerate:
        upstream = [generate.submit(days, tickets_per_store_day, seed)]

    loads = [
        load_vendor.submit(v, full_refresh, wait_for=upstream)
        for v in (vendors or VENDORS)
    ]
    dbt_build.submit(dbt_select, wait_for=loads).result()
