import csv
import json
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

import pytest

from dispensary_pos_analytics.generate import write_all
from dispensary_pos_analytics.generate.vendors.greentill import money
from dispensary_pos_analytics.generate.world import WorldConfig, simulate


@pytest.fixture(scope="module")
def ds():
    # Small but complete: all 14 stores, 3 weeks, includes a Friday deal day.
    return simulate(WorldConfig(days=21, tickets_per_store_day=30, seed=1))


@pytest.fixture(scope="module")
def out(ds, tmp_path_factory) -> Path:
    root = tmp_path_factory.mktemp("raw")
    write_all(ds, root)
    return root


def test_sample_covers_edge_cases(ds):
    assert any(s.voided_at for s in ds.sales)
    assert any(s.refunded_at for s in ds.sales)
    assert any(s.customer is None for s in ds.sales)
    assert any(s.order_discount_cents for s in ds.sales)
    vendors_by_customer = defaultdict(set)
    for s in ds.sales:
        if s.customer:
            vendors_by_customer[s.customer.customer_id].add(s.store.vendor)
    assert any(len(v) > 1 for v in vendors_by_customer.values()), (
        "need cross-vendor customers"
    )


# --- LeafLedger -----------------------------------------------------------------------


def _ll_orders(out):
    for page in sorted((out / "leafledger").rglob("page_*.json")):
        yield from json.loads(page.read_text())["orders"]


def test_leafledger_latest_version_matches_truth(ds, out):
    latest = {}
    for o in _ll_orders(out):
        if (
            o["order_id"] not in latest
            or o["updated_at"] >= latest[o["order_id"]]["updated_at"]
        ):
            latest[o["order_id"]] = o
    sales = ds.sales_for("leafledger")
    assert len(latest) == len(sales)
    assert sorted(o["status"] for o in latest.values()) == sorted(
        s.final_status for s in sales
    )


def test_leafledger_amounts_reconcile(out):
    for o in _ll_orders(out):
        net = sum(
            li["qty"] * li["unit_price_cents"]
            - sum(d["amount_cents"] for d in li["discounts"])
            for li in o["line_items"]
        )
        tax = sum(t["amount_cents"] for t in o["taxes"])
        assert net + tax == o["payments"][0]["amount_cents"]


def test_leafledger_order_resent_on_status_change(ds, out):
    versions = defaultdict(int)
    for o in _ll_orders(out):
        versions[o["order_id"]] += 1
    changed = sum(1 for s in ds.sales_for("leafledger") if s.voided_at or s.refunded_at)
    assert sum(1 for n in versions.values() if n == 2) == changed


# --- GreenTill ------------------------------------------------------------------------


def _gt_rows(out):
    for path in sorted((out / "greentill").rglob("*.csv")):
        with path.open() as f:
            for row in csv.DictReader(f):
                yield path.name, row


def test_money_format():
    assert money(4000) == "$40.00"
    assert money(-400) == "($4.00)"
    assert money(123456) == "$1,234.56"


def test_greentill_receipt_no_only_unique_within_store(out):
    stores_per_receipt = defaultdict(set)
    for _, row in _gt_rows(out):
        stores_per_receipt[row["receipt_no"]].add(row["store_code"])
    assert any(len(s) > 1 for s in stores_per_receipt.values())


def test_greentill_rows_repeat_across_snapshots(out):
    files_per_receipt = defaultdict(set)
    for fname, row in _gt_rows(out):
        files_per_receipt[(row["store_code"], row["receipt_no"])].add(fname)
    assert max(len(f) for f in files_per_receipt.values()) > 1


def test_greentill_order_level_amounts_repeated_per_line(out):
    by_receipt = defaultdict(list)
    for fname, row in _gt_rows(out):
        by_receipt[(fname, row["store_code"], row["receipt_no"])].append(row)
    multi = [rows for rows in by_receipt.values() if len(rows) > 1]
    assert multi
    for rows in multi:
        assert len({r["order_tax"] for r in rows}) == 1
        assert len({r["order_total"] for r in rows}) == 1


def test_greentill_deduped_receipts_match_truth(ds, out):
    receipts = defaultdict(list)
    for _, row in _gt_rows(out):
        receipts[(row["store_code"], row["receipt_no"])].append(row)
    sales_receipts = {k: v for k, v in receipts.items() if not v[0]["orig_receipt_no"]}
    returns = {k: v for k, v in receipts.items() if v[0]["orig_receipt_no"]}

    sales = ds.sales_for("greentill")
    # Same-day voids never reach a nightly file.
    assert len(sales_receipts) == sum(1 for s in sales if not s.voided_at)
    assert len(returns) == sum(1 for s in sales if s.refunded_at)
    for rows in returns.values():
        assert all(int(r["qty"]) < 0 for r in rows)
        assert (rows[0]["store_code"], rows[0]["orig_receipt_no"]) in sales_receipts


# --- Canopy ---------------------------------------------------------------------------


def _cnp(out, table):
    rows = []
    for path in sorted((out / "canopy" / table).glob("*.jsonl")):
        rows += [json.loads(line) for line in path.read_text().splitlines()]
    return rows


def _apply_cdc(rows, key):
    state = {}
    for r in sorted(rows, key=lambda r: r["_seq"]):
        if r["_op"] == "D":
            state.pop(r[key], None)
        else:
            state[r[key]] = r
    return state


def test_canopy_seq_is_unique(out):
    seqs = [
        r["_seq"]
        for t in ("products", "customers", "tickets", "ticket_lines")
        for r in _cnp(out, t)
    ]
    assert len(seqs) == len(set(seqs))


def test_canopy_cdc_apply_matches_truth(ds, out):
    tickets = _apply_cdc(_cnp(out, "tickets"), "ticket_id")
    sales = ds.sales_for("canopy")
    assert len(tickets) == sum(1 for s in sales if not s.voided_at)
    assert sum(t["status"] == "refunded" for t in tickets.values()) == sum(
        1 for s in sales if s.refunded_at and not s.voided_at
    )
    lines = _apply_cdc(_cnp(out, "ticket_lines"), "line_id")
    assert {ln["ticket_id"] for ln in lines.values()} == set(tickets)


def test_canopy_tax_backout_close_to_truth(ds, out):
    sales = ds.sales_for("canopy")
    tickets = sorted(_cnp(out, "tickets"), key=lambda r: r["ticket_id"])
    inserts = [t for t in tickets if t["_op"] == "I"]
    for t, s in zip(inserts, sales, strict=True):
        pre_tax = Decimal(str(t["total"])) / (1 + Decimal(str(s.store.total_tax_rate)))
        assert abs(pre_tax * 100 - s.subtotal_cents) <= 5  # rounding drift, in cents


def test_canopy_customer_updates_reflect_history(ds, out):
    rows = _cnp(out, "customers")
    updates = [r for r in rows if r["_op"] == "U"]
    assert updates, "expected customer U rows from attribute changes"
    by_id = {c.customer_id: c for c in ds.customers}
    for u in updates:
        assert by_id[u["customer_id"] - 90000].history
    latest = _apply_cdc(rows, "customer_id")
    assert len(latest) == len({r["customer_id"] for r in rows if r["_op"] == "I"})


def test_feeds_show_customer_details_as_of_sale_date(ds, out):
    """A changed phone must appear in LeafLedger only on orders after the change."""
    changed = {
        c.customer_id: c
        for c in ds.customers
        if any("phone" in d for _, d in c.history)
    }
    checked = 0
    for o in _ll_orders(out):
        cust = o["customer"]
        if not cust:
            continue
        cid = int(cust["loyalty_id"].split("-")[1])
        if cid in changed:
            c = changed[cid]
            sold_local = next(
                s
                for s in ds.sales_for("leafledger")
                if s.customer
                and s.customer.customer_id == cid
                and s.sold_at.strftime("%Y-%m-%dT%H:%M:%SZ") == o["created_at"]
            )
            assert cust["phone"] == "+1" + c.as_of(sold_local.local_date()).phone
            checked += 1
    assert checked
