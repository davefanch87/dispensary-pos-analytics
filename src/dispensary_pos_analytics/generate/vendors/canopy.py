"""Canopy: normalized CDC extracts, one JSON-lines file per table per day.

Output: <out>/canopy/<table>/YYYY-MM-DD.jsonl  (UTC date of the change)
Tables: products, customers, tickets, ticket_lines

Every row carries `_op` (I/U/D), `_seq` (global, monotonic) and `_ts_ms`.
- Prices are tax-inclusive; discounts are ticket-level only.
- Voids are D rows on the ticket and its lines.
- Customer attribute changes arrive as U rows on customers.
- Refunds arrive later as a U row on the ticket (status=refunded).
- Products carry net_weight + uom (g, mg, oz).
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime, time
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from ..models import Customer, Product, Sale
from ._common import epoch_ms, stable_int, write_jsonl

VENDOR = "canopy"
TABLES = ("products", "customers", "tickets", "ticket_lines")


def dollars(cents: Decimal | int) -> float:
    return float(
        (Decimal(cents) / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    )


def tax_inclusive(cents: int, rate: float) -> Decimal:
    return Decimal(cents) * (1 + Decimal(str(rate)))


def _product_row(p: Product, product_id: int) -> dict:
    if p.thc_mg is not None:
        net_weight, uom = p.thc_mg, "mg"
    elif p.weight_g == 28.0:
        net_weight, uom = 1, "oz"
    else:
        net_weight, uom = p.weight_g, "g"
    return {
        "product_id": product_id,
        "sku": p.sku,
        "upc": f"{stable_int(VENDOR, 'upc', p.product_id) % 10**12:012d}",
        "name": p.name,
        "category": p.category.upper(),
        "strain": p.strain,
        "thc_pct": p.thc_pct,
        "net_weight": net_weight,
        "uom": uom,
    }


def _customer_row(c: Customer) -> dict:
    return {
        "customer_id": 90000 + c.customer_id,
        "first_name": c.first_name,
        "last_name": c.last_name,
        "email": c.email.lower(),
        "phone": c.phone,
        "dob": c.dob.isoformat(),
    }


def write(sales: list[Sale], products: list[Product], out_dir: Path) -> list[Path]:
    product_ids = {p.product_id: 3300 + i for i, p in enumerate(products, start=1)}

    # (ts, ordering, table, row) -- ordering keeps parents before children at a tie.
    changes: list[tuple[datetime, int, str, dict]] = []

    if sales:
        first_ts = sales[0].sold_at
        for p in products:
            changes.append(
                (
                    first_ts,
                    0,
                    "products",
                    {"_op": "I", **_product_row(p, product_ids[p.product_id])},
                )
            )

    seen_customers: set[int] = set()
    line_id = 1120000
    for ticket_id, s in enumerate(sales, start=558000):
        rate = s.store.total_tax_rate
        c = s.customer
        if c and c.customer_id not in seen_customers:
            seen_customers.add(c.customer_id)
            first_day = s.local_date()
            changes.append(
                (
                    s.sold_at,
                    1,
                    "customers",
                    {"_op": "I", **_customer_row(c.as_of(first_day))},
                )
            )
            for effective, _ in c.history:
                if effective > first_day:
                    ts = datetime.combine(effective, time(12), tzinfo=UTC)
                    changes.append(
                        (
                            ts,
                            1,
                            "customers",
                            {"_op": "U", **_customer_row(c.as_of(effective))},
                        )
                    )

        line_rows = []
        for line in s.lines:
            line_id += 1
            line_rows.append(
                {
                    "line_id": line_id,
                    "ticket_id": ticket_id,
                    "product_id": product_ids[line.product.product_id],
                    "qty": line.qty,
                    "price": dollars(tax_inclusive(line.gross_cents, rate)),
                }
            )
        gross = sum(r["price"] for r in line_rows)
        discount = dollars(tax_inclusive(s.discount_cents, rate))
        ticket = {
            "ticket_id": ticket_id,
            "location_id": s.store.vendor_store_code,
            "customer_id": 90000 + c.customer_id if c else None,
            "status": "closed",
            "opened_ms": epoch_ms(s.sold_at) - 60_000 * (1 + stable_int(s.sale_id) % 8),
            "closed_ms": epoch_ms(s.sold_at),
            "subtotal": round(gross, 2),
            "discount_amt": discount,
            "total": round(gross - discount, 2),
            "payment_type": s.payment_method.upper(),
            "refunded_ms": None,
        }
        changes.append((s.sold_at, 2, "tickets", {"_op": "I", **ticket}))
        changes.extend(
            (s.sold_at, 3, "ticket_lines", {"_op": "I", **r}) for r in line_rows
        )

        if s.voided_at:
            changes.append(
                (s.voided_at, 2, "tickets", {"_op": "D", "ticket_id": ticket_id})
            )
            changes.extend(
                (s.voided_at, 3, "ticket_lines", {"_op": "D", "line_id": r["line_id"]})
                for r in line_rows
            )
        if s.refunded_at:
            changes.append(
                (
                    s.refunded_at,
                    2,
                    "tickets",
                    {
                        "_op": "U",
                        **ticket,
                        "status": "refunded",
                        "refunded_ms": epoch_ms(s.refunded_at),
                    },
                )
            )

    files: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for seq, (ts, _, table, row) in enumerate(
        sorted(changes, key=lambda ch: (ch[0], ch[1])), start=10000
    ):
        row = {
            "_op": row["_op"],
            "_seq": seq,
            "_ts_ms": epoch_ms(ts),
            **{k: v for k, v in row.items() if k != "_op"},
        }
        files[(table, ts.date().isoformat())].append(row)

    written = []
    for (table, day), rows in sorted(files.items()):
        path = out_dir / VENDOR / table / f"{day}.jsonl"
        write_jsonl(path, rows)
        written.append(path)
    return written
