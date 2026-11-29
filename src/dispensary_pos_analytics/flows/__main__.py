"""Run or serve the Prefect pipeline.

uv run python -m dispensary_pos_analytics.flows                 # load new files + dbt build
uv run python -m dispensary_pos_analytics.flows --regenerate --full-refresh
uv run python -m dispensary_pos_analytics.flows serve           # daily schedule (06:00)
"""

import argparse

from .pipeline import pos_pipeline


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", nargs="?", choices=["run", "serve"], default="run")
    parser.add_argument("--regenerate", action="store_true")
    parser.add_argument("--full-refresh", action="store_true")
    parser.add_argument("--dbt-select")
    parser.add_argument("--cron", default="0 6 * * *", help="schedule for `serve`")
    args = parser.parse_args()

    if args.command == "serve":
        pos_pipeline.serve(name="daily", cron=args.cron)
    else:
        pos_pipeline(
            regenerate=args.regenerate,
            full_refresh=args.full_refresh,
            dbt_select=args.dbt_select,
        )


if __name__ == "__main__":
    main()
