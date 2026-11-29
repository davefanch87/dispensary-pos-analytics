"""Raw landing definitions: one Feed per RAW table.

Raw tables keep data exactly as received (VARIANT for JSON, all-VARCHAR for CSV)
plus file lineage columns. All parsing/cleaning happens in dbt staging.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from ..generate.vendors import canopy
from ..generate.vendors.greentill import COLUMNS as GREENTILL_COLUMNS
from .adapters import LEAFLEDGER_ORDERS, leafledger_unpage

STAGE = "VENDOR_LANDING"

FILE_FORMATS = {
    # JSON lines: one record per line.
    "FF_JSON": "type = json strip_outer_array = false",
    # Preserve the CSV as received: no trimming, blanks stay empty strings.
    "FF_CSV": (
        "type = csv skip_header = 1 field_optionally_enclosed_by = '\"' "
        "empty_field_as_null = false null_if = () trim_space = false"
    ),
}

LINEAGE_COLUMNS = (
    "_file_name varchar",
    "_file_row_number number",
    "_file_last_modified timestamp_ntz",
    "_loaded_at timestamp_ltz default current_timestamp()",
)


@dataclass(frozen=True)
class Feed:
    vendor: str
    table: str
    subdir: str  # path under the local raw root == path under the stage
    file_glob: str
    file_format: str
    columns: tuple[str, ...] = ("raw",)  # ("raw",) means one VARIANT column
    raw_expr: str = "$1"  # what lands in `raw` (VARIANT feeds only)
    # Extra lineage columns lifted from the record envelope: (name, type, expr).
    extra_columns: tuple[tuple[str, str, str], ...] = ()
    # Adapter run before upload to produce landing files at record grain.
    prepare: Callable[[Path], object] | None = None

    @property
    def is_variant(self) -> bool:
        return self.columns == ("raw",)

    def ddl(self) -> str:
        data_type = "variant" if self.is_variant else "varchar"
        cols = [f"{c} {data_type}" for c in self.columns]
        cols += [f"{name} {typ}" for name, typ, _ in self.extra_columns]
        cols += list(LINEAGE_COLUMNS)
        return (
            f"create table if not exists {self.table} (\n  "
            + ",\n  ".join(cols)
            + "\n)"
        )

    def copy_sql(self) -> str:
        targets = [
            *self.columns,
            *(name for name, _, _ in self.extra_columns),
            "_file_name",
            "_file_row_number",
            "_file_last_modified",
        ]
        data = (
            [self.raw_expr]
            if self.is_variant
            else [f"${i}" for i in range(1, len(self.columns) + 1)]
        )
        sources = [
            *data,
            *(expr for _, _, expr in self.extra_columns),
            "metadata$filename",
            "metadata$file_row_number",
            "metadata$file_last_modified",
        ]
        ext = self.file_glob.removeprefix("*").replace(".", "[.]")
        return (
            f"copy into {self.table} ({', '.join(targets)})\n"
            f"from (select {', '.join(sources)} from @{STAGE}/{self.subdir}/)\n"
            f"file_format = (format_name = {self.file_format})\n"
            f"pattern = '.*{ext}([.]gz)?'"
        )

    def local_dirs(self, root: Path) -> list[Path]:
        """Directories under root/subdir that directly contain matching files."""
        base = root / self.subdir
        if not base.exists():
            return []
        return sorted({p.parent for p in base.rglob(self.file_glob) if p.is_file()})


FEEDS: list[Feed] = [
    Feed(
        "leafledger",
        "leafledger_orders",  # one row per order version
        LEAFLEDGER_ORDERS,
        "*.jsonl",
        "FF_JSON",
        raw_expr="$1:order",
        extra_columns=(("_api_page", "number", "$1:page::number"),),
        prepare=leafledger_unpage,
    ),
    Feed(
        "greentill",
        "greentill_sales_lines",
        "greentill",
        "*.csv",
        "FF_CSV",
        tuple(GREENTILL_COLUMNS),
    ),
    *[
        Feed("canopy", f"canopy_{t}", f"canopy/{t}", "*.jsonl", "FF_JSON")
        for t in canopy.TABLES
    ],
]
