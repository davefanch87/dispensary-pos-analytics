"""Synthetic multi-vendor POS feed generation."""

from pathlib import Path

from .models import Dataset
from .vendors import canopy, greentill, leafledger


def write_all(ds: Dataset, out_dir: Path) -> dict[str, list[Path]]:
    """Render the dataset into each vendor's raw feed format under out_dir/<vendor>/."""
    return {
        "leafledger": leafledger.write(ds.sales_for("leafledger"), out_dir),
        "greentill": greentill.write(ds.sales_for("greentill"), out_dir),
        "canopy": canopy.write(ds.sales_for("canopy"), ds.products, out_dir),
    }
