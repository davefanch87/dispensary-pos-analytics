"""Simulate a year of dispensary sales and write raw vendor feeds locally.

uv run python -m dispensary_pos_analytics.generate --clean            # full year
uv run python -m dispensary_pos_analytics.generate --clean --days 14 --tickets 40
"""

import argparse
import shutil
import time
from datetime import date
from pathlib import Path

from . import write_all
from .models import VENDORS
from .outputs import write_seeds, write_truth
from .world import WorldConfig, simulate


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--out", type=Path, default=Path("data/raw"))
    parser.add_argument("--truth", type=Path, default=Path("data/truth"))
    parser.add_argument("--seeds", type=Path, default=Path("dbt/seeds"))
    parser.add_argument("--start", type=date.fromisoformat, default=WorldConfig.start)
    parser.add_argument("--days", type=int, default=WorldConfig.days)
    parser.add_argument(
        "--tickets",
        type=float,
        default=WorldConfig.tickets_per_store_day,
        help="average tickets per store per day",
    )
    parser.add_argument("--seed", type=int, default=WorldConfig.seed)
    parser.add_argument(
        "--clean",
        action="store_true",
        help="delete existing <out>/<vendor>/ dirs before writing",
    )
    args = parser.parse_args()

    if args.clean:
        for vendor in VENDORS:
            shutil.rmtree(args.out / vendor, ignore_errors=True)

    t0 = time.perf_counter()
    cfg = WorldConfig(
        start=args.start,
        days=args.days,
        tickets_per_store_day=args.tickets,
        seed=args.seed,
    )
    ds = simulate(cfg)
    print(
        f"simulated {len(ds.sales):,} sales, {len(ds.customers):,} customers, "
        f"{len(ds.products)} products, {len(ds.stores)} stores "
        f"({time.perf_counter() - t0:.0f}s)"
    )

    write_seeds(ds, args.seeds)
    write_truth(ds, args.truth)
    print(
        f"seeds -> {args.seeds}, truth -> {args.truth} ({time.perf_counter() - t0:.0f}s)"
    )

    for vendor, paths in write_all(ds, args.out).items():
        print(
            f"{vendor:<11} {len(ds.sales_for(vendor)):>9,} sales -> {len(paths):>5} files "
            f"in {args.out / vendor} ({time.perf_counter() - t0:.0f}s)"
        )


if __name__ == "__main__":
    main()
