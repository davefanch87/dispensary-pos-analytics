"""LeafLedger: nested JSON order documents, paged API extracts.

Output: <out>/leafledger/api_pages/extract_date=YYYY-MM-DD/page_NNNN.json
(raw API responses; load.adapters.leafledger_unpage turns them into order lines)

Each extract date holds every order whose `updated_at` (UTC) falls on that
day, so an order that is later voided or refunded is re-sent in full with a
newer `updated_at` and new `status`. Consumers must keep the latest version.
"""

from __future__ import annotations

from datetime import datetime
from itertools import groupby
from pathlib import Path

from ..models import Customer, Product, Sale
from ._common import stable_hex, stable_int, write_json

PAGE_SIZE = 100
VENDOR = "leafledger"


def _iso(ts: datetime) -> str:
    return ts.strftime("%Y-%m-%dT%H:%M:%SZ")


def vendor_product_id(p: Product) -> str:
    return f"p_{stable_hex(8, VENDOR, p.product_id)}"


def _sku(p: Product) -> str | None:
    # ~1 in 8 products were set up without a SKU in this POS.
    return None if stable_int(VENDOR, "sku", p.product_id) % 8 == 0 else p.sku


def _customer(c: Customer | None) -> dict | None:
    if c is None:
        return None
    return {
        "loyalty_id": f"LLC-{c.customer_id:06d}",
        "first_name": c.first_name,
        "last_name": c.last_name,
        "phone": f"+1{c.phone}",
        "dob": c.dob.isoformat(),
    }


def _allocate(total: int, weights: list[int]) -> list[int]:
    """Split `total` cents across lines proportionally; remainder to last line."""
    if total == 0 or not weights:
        return [0] * len(weights)
    denom = sum(weights) or 1
    shares = [total * w // denom for w in weights]
    shares[-1] += total - sum(shares)
    return shares


def order_document(sale: Sale, status: str, updated_at: datetime) -> dict:
    # LeafLedger only supports line-level discounts, so the order-level promo
    # is spread across lines under its own code.
    order_shares = _allocate(
        sale.order_discount_cents, [ln.net_cents for ln in sale.lines]
    )
    line_items = []
    for i, (line, share) in enumerate(
        zip(sale.lines, order_shares, strict=True), start=1
    ):
        discounts = []
        if line.discount_cents:
            discounts.append(
                {"code": line.discount_code, "amount_cents": line.discount_cents}
            )
        if share:
            discounts.append({"code": sale.order_discount_code, "amount_cents": share})
        p = line.product
        line_items.append(
            {
                "line_id": i,
                "product_id": vendor_product_id(p),
                "sku": _sku(p),
                "name": p.name,
                "category": p.category,
                "weight_g": p.weight_g,
                "thc_mg": p.thc_mg,
                "qty": line.qty,
                "unit_price_cents": line.unit_price_cents,
                "discounts": discounts,
            }
        )

    return {
        "order_id": f"LL-{stable_hex(12, VENDOR, sale.sale_id)}",
        "store_id": sale.store.vendor_store_code,
        "status": status,
        "created_at": _iso(sale.sold_at),
        "updated_at": _iso(updated_at),
        "customer": _customer(sale.customer_as_seen()),
        "line_items": line_items,
        "taxes": [{"type": k, "amount_cents": v} for k, v in sale.taxes.items()],
        "payments": [{"method": sale.payment_method, "amount_cents": sale.total_cents}],
    }


def write(sales: list[Sale], out_dir: Path) -> list[Path]:
    # One version of the order per state change.
    versions: list[tuple[datetime, Sale, str]] = []
    for s in sales:
        versions.append((s.sold_at, s, "completed"))
        if s.voided_at:
            versions.append((s.voided_at, s, "voided"))
        if s.refunded_at:
            versions.append((s.refunded_at, s, "refunded"))

    versions.sort(key=lambda v: v[0])

    written = []
    for day, group in groupby(versions, key=lambda v: v[0].date().isoformat()):
        orders = [order_document(sale, status, ts) for ts, sale, status in group]
        pages = [orders[i : i + PAGE_SIZE] for i in range(0, len(orders), PAGE_SIZE)]
        for n, page in enumerate(pages, start=1):
            path = (
                out_dir
                / VENDOR
                / "api_pages"
                / f"extract_date={day}"
                / f"page_{n:04d}.json"
            )
            write_json(
                path,
                {
                    "page": n,
                    "page_size": PAGE_SIZE,
                    "total_pages": len(pages),
                    "next_page": n + 1 if n < len(pages) else None,
                    "orders": page,
                },
            )
            written.append(path)
    return written
