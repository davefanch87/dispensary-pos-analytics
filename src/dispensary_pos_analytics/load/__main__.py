"""Load local vendor feed files into Snowflake RAW.

uv run python -m dispensary_pos_analytics.load                       # new files only
uv run python -m dispensary_pos_analytics.load --vendor greentill
uv run python -m dispensary_pos_analytics.load --full-refresh        # clear + reload
"""

import argparse
import logging
import sys
import time
from pathlib import Path

from ..generate.models import VENDORS
from .connection import connect
from .feeds import FEEDS
from .loader import load, table_counts


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--src", type=Path, default=Path("data/raw"))
    parser.add_argument(
        "--vendor",
        choices=VENDORS,
        action="append",
        help="limit to vendor(s); repeatable",
    )
    parser.add_argument(
        "--full-refresh",
        action="store_true",
        help="clear stage files and truncate RAW tables first",
    )
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S"
    )
    logging.getLogger("snowflake").setLevel(logging.WARNING)

    feeds = [f for f in FEEDS if not args.vendor or f.vendor in args.vendor]
    t0 = time.perf_counter()
    with connect() as conn:
        results = load(
            conn, feeds, args.src, refresh=args.full_refresh, workers=args.workers
        )
        counts = table_counts(conn, feeds)

    print(
        f"\n{'table':<26}{'uploaded':>9}{'skipped':>9}{'files+':>8}{'rows+':>11}"
        f"{'total rows':>12}{'files':>7}"
    )
    for r in results:
        rows, files = counts[r.table]
        print(
            f"{r.table:<26}{r.uploaded:>9,}{r.skipped:>9,}{r.files_loaded:>8,}"
            f"{r.rows_loaded:>11,}{rows:>12,}{files:>7,}"
        )
    print(f"done in {time.perf_counter() - t0:.0f}s")

    errors = [e for r in results for e in r.errors]
    if errors:
        print(f"\n{len(errors)} file errors:", *errors[:20], sep="\n  ")
        sys.exit(1)


if __name__ == "__main__":
    main()
