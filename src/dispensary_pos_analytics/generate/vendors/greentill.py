"""GreenTill: flat CSV, one row per line item, rolling 7-day nightly snapshots.

Output: <out>/greentill/<store_code>/sales_YYYYMMDD.csv

Quirks (intentional):
- Each nightly file re-exports the trailing 7 local days -> rows repeat across files.
- Timestamps are store-local with no zone.
- Money is a formatted string; negatives in parentheses.
- order_discount / order_tax / order_total are repeated on every line row.
- Voided receipts silently drop out of later snapshots.
- receipt_no is only unique within a store (every store starts at GT-104001).
- Refunds are new receipts with negative qty and orig_receipt_no.
- Phone/email formatting and product naming are inconsistent.
"""

from __future__ import annotations

import csv
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from ..models import Product, Sale
from ._common import date_range, pick

VENDOR = "greentill"
SNAPSHOT_DAYS = 7

COLUMNS = [
    "receipt_no",
    "orig_receipt_no",
    "store_code",
    "sold_at",
    "customer_name",
    "customer_phone",
    "customer_email",
    "item_name",
    "category",
    "qty",
    "unit_price",
    "line_discount",
    "order_discount",
    "order_tax",
    "order_total",
    "payment_type",
]

CATEGORY_LABELS = {
    "flower": "Flower",
    "preroll": "Pre-Roll",
    "vape": "Vape Cartridge",
    "edible": "Edible",
    "concentrate": "Concentrate",
}

WEIGHT_SLANG = {1.0: "1g", 3.5: "1/8", 7.0: "1/4", 14.0: "1/2", 28.0: "1 oz"}


@dataclass
class Receipt:
    receipt_no: str
    sale: Sale
    at: datetime  # UTC
    is_return: bool
    orig_receipt_no: str | None = None


def money(cents: int) -> str:
    s = f"${abs(cents) / 100:,.2f}"
    return f"({s})" if cents < 0 else s


def local_ts(ts: datetime, tz) -> str:
    lt = ts.astimezone(tz)
    hour = lt.hour % 12 or 12
    return f"{lt:%m/%d/%Y} {hour}:{lt:%M} {'AM' if lt.hour < 12 else 'PM'}"


def format_phone(digits: str, key: str) -> str:
    a, b, c = digits[:3], digits[3:6], digits[6:]
    return pick(
        [f"({a}) {b}-{c}", f"{a}.{b}.{c}", f"{a}-{b}-{c}", digits], "phone", key
    )


def format_email(email: str, key: str) -> str:
    return pick([email, email.lower(), email.upper(), f" {email} "], "email", key)


def item_name(p: Product, store_code: str) -> str:
    """Budtender-entered names differ by store."""
    if p.thc_mg is not None:
        options = [
            f"{p.name} {p.thc_mg}mg",
            f"{p.name.upper()} {p.thc_mg}MG",
            f"{p.name} - {p.thc_mg} mg",
        ]
    elif p.weight_g is not None:
        g = f"{p.weight_g:g}"
        slang = WEIGHT_SLANG.get(p.weight_g, f"{g}g")
        options = [f"{p.name} {g}g", f"{p.name.upper()} - {slang}", f"{p.name} ({g} g)"]
    else:
        options = [p.name]
    return pick(options, "item", p.product_id, store_code)


def _receipts(sales: list[Sale]) -> list[Receipt]:
    """Assign sequential receipt numbers per store in time order."""
    events: list[tuple[datetime, Sale, bool]] = []
    for s in sales:
        events.append((s.sold_at, s, False))
        if s.refunded_at:
            events.append((s.refunded_at, s, True))
    events.sort(key=lambda e: (e[1].store.store_id, e[0]))

    receipts: list[Receipt] = []
    counters: dict[str, int] = defaultdict(lambda: 104000)
    original_no: dict[str, str] = {}
    for at, sale, is_return in events:
        store = sale.store.store_id
        counters[store] += 1
        no = f"GT-{counters[store]}"
        if is_return:
            receipts.append(Receipt(no, sale, at, True, original_no[sale.sale_id]))
        else:
            original_no[sale.sale_id] = no
            receipts.append(Receipt(no, sale, at, False))
    return receipts


def _rows(r: Receipt) -> list[dict]:
    s = r.sale
    sign = -1 if r.is_return else 1
    c = s.customer_as_seen()
    key = r.receipt_no
    rows = []
    for line in s.lines:
        rows.append(
            {
                "receipt_no": r.receipt_no,
                "orig_receipt_no": r.orig_receipt_no or "",
                "store_code": s.store.vendor_store_code,
                "sold_at": local_ts(r.at, s.store.tz),
                "customer_name": f"{c.first_name} {c.last_name}" if c else "",
                "customer_phone": format_phone(c.phone, key) if c else "",
                "customer_email": format_email(c.email, key) if c else "",
                "item_name": item_name(line.product, s.store.vendor_store_code),
                "category": CATEGORY_LABELS[line.product.category],
                "qty": sign * line.qty,
                "unit_price": money(line.unit_price_cents),
                "line_discount": money(sign * line.discount_cents),
                "order_discount": money(sign * s.order_discount_cents),
                "order_tax": money(sign * s.tax_cents),
                "order_total": money(sign * s.total_cents),
                "payment_type": s.payment_method.replace("_", " ").title(),
            }
        )
    return rows


def _voided_by(r: Receipt, snapshot_day: date) -> bool:
    voided = r.sale.voided_at
    return bool(voided and voided.astimezone(r.sale.store.tz).date() <= snapshot_day)


def write(sales: list[Sale], out_dir: Path) -> list[Path]:
    # store_code -> local receipt date -> receipts
    index: dict[str, dict[date, list[Receipt]]] = defaultdict(lambda: defaultdict(list))
    for r in _receipts(sales):
        s = r.sale
        index[s.store.vendor_store_code][r.at.astimezone(s.store.tz).date()].append(r)

    written = []
    for store_code, by_day in sorted(index.items()):
        for snap in date_range(min(by_day), max(by_day)):
            path = out_dir / VENDOR / store_code / f"sales_{snap:%Y%m%d}.csv"
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=COLUMNS)
                w.writeheader()
                for back in range(SNAPSHOT_DAYS - 1, -1, -1):
                    for r in by_day.get(snap - timedelta(days=back), []):
                        if not _voided_by(r, snap):
                            w.writerows(_rows(r))
            written.append(path)
    return written
