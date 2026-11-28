"""Non-feed outputs of the simulator.

- dbt seeds: reference data a real analytics team would maintain by hand
  (store registry, master product catalog, tax rates). Committed to the repo.
- truth: the simulator's ground truth, used only to validate the pipeline.
  Never loaded as a source for models.
"""

from __future__ import annotations

import csv
import gzip
import json
from pathlib import Path

from .models import Dataset


def _write_csv(path: Path, header: list[str], rows, gz: bool = False) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    opener = gzip.open if gz else open
    with opener(path, "wt", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    return path


def write_seeds(ds: Dataset, seeds_dir: Path) -> list[Path]:
    stores = _write_csv(
        seeds_dir / "stores.csv",
        [
            "store_id",
            "vendor",
            "vendor_store_code",
            "store_name",
            "city",
            "market",
            "timezone",
            "license_number",
        ],
        (
            [
                s.store_id,
                s.vendor,
                s.vendor_store_code,
                s.name,
                s.city,
                s.market,
                s.timezone,
                s.license_number,
            ]
            for s in ds.stores
        ),
    )
    tax_rows = sorted(
        {
            (s.market, kind, rate)
            for s in ds.stores
            for kind, rate in s.tax_rates.items()
        }
    )
    taxes = _write_csv(
        seeds_dir / "market_tax_rates.csv", ["market", "tax_type", "rate"], tax_rows
    )
    catalog = _write_csv(
        seeds_dir / "product_catalog.csv",
        [
            "product_id",
            "sku",
            "product_name",
            "brand",
            "category",
            "strain",
            "weight_g",
            "thc_mg",
            "thc_pct",
            "list_price",
        ],
        (
            [
                p.product_id,
                p.sku,
                p.name,
                p.brand or "",
                p.category,
                p.strain or "",
                "" if p.weight_g is None else p.weight_g,
                "" if p.thc_mg is None else p.thc_mg,
                "" if p.thc_pct is None else p.thc_pct,
                f"{p.unit_price_cents / 100:.2f}",
            ]
            for p in ds.products
        ),
    )
    return [stores, taxes, catalog]


def write_truth(ds: Dataset, truth_dir: Path) -> list[Path]:
    customers = _write_csv(
        truth_dir / "customers.csv.gz",
        ["customer_id", "first_name", "last_name", "email", "phone", "dob", "history"],
        (
            [
                c.customer_id,
                c.first_name,
                c.last_name,
                c.email,
                c.phone,
                c.dob.isoformat(),
                json.dumps([[d.isoformat(), delta] for d, delta in c.history])
                if c.history
                else "",
            ]
            for c in ds.customers
        ),
        gz=True,
    )
    sales = _write_csv(
        truth_dir / "sales.csv.gz",
        [
            "sale_id",
            "store_id",
            "vendor",
            "sold_at_utc",
            "local_date",
            "customer_id",
            "status",
            "gross",
            "discount",
            "subtotal",
            "tax",
            "total",
            "order_discount_code",
            "payment_method",
            "voided_at_utc",
            "refunded_at_utc",
        ],
        (
            [
                s.sale_id,
                s.store.store_id,
                s.store.vendor,
                s.sold_at.isoformat(),
                s.local_date().isoformat(),
                s.customer.customer_id if s.customer else "",
                s.final_status,
                sum(ln.gross_cents for ln in s.lines) / 100,
                s.discount_cents / 100,
                s.subtotal_cents / 100,
                s.tax_cents / 100,
                s.total_cents / 100,
                s.order_discount_code or "",
                s.payment_method,
                s.voided_at.isoformat() if s.voided_at else "",
                s.refunded_at.isoformat() if s.refunded_at else "",
            ]
            for s in ds.sales
        ),
        gz=True,
    )
    lines = _write_csv(
        truth_dir / "sale_lines.csv.gz",
        [
            "sale_id",
            "line_no",
            "product_id",
            "qty",
            "unit_price",
            "discount",
            "discount_code",
        ],
        (
            [
                s.sale_id,
                i,
                ln.product.product_id,
                ln.qty,
                ln.unit_price_cents / 100,
                ln.discount_cents / 100,
                ln.discount_code or "",
            ]
            for s in ds.sales
            for i, ln in enumerate(s.lines, start=1)
        ),
        gz=True,
    )
    return [customers, sales, lines]
