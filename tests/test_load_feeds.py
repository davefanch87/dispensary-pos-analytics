"""Offline tests for the RAW landing definitions (no Snowflake connection)."""

import json
import os

from dispensary_pos_analytics.generate.vendors.greentill import COLUMNS
from dispensary_pos_analytics.load.adapters import leafledger_unpage
from dispensary_pos_analytics.load.feeds import FEEDS, STAGE


def _feed(table):
    return next(f for f in FEEDS if f.table == table)


def test_one_feed_per_raw_table():
    assert [f.table for f in FEEDS] == [
        "leafledger_orders",
        "greentill_sales_lines",
        "canopy_products",
        "canopy_customers",
        "canopy_tickets",
        "canopy_ticket_lines",
    ]


def test_json_feeds_land_as_variant_with_lineage():
    ddl = _feed("canopy_tickets").ddl()
    assert "raw variant" in ddl
    for col in ("_file_name", "_file_row_number", "_file_last_modified", "_loaded_at"):
        assert col in ddl


def test_greentill_lands_all_varchar_in_header_order():
    feed = _feed("greentill_sales_lines")
    assert feed.columns == tuple(COLUMNS)
    assert "unit_price varchar" in feed.ddl()
    sql = feed.copy_sql()
    assert f"${len(COLUMNS)}," in sql and f"${len(COLUMNS) + 1}" not in sql


def test_copy_reads_from_matching_stage_prefix():
    sql = _feed("leafledger_orders").copy_sql()
    assert f"@{STAGE}/leafledger/orders/" in sql
    assert "pattern = '.*[.]jsonl([.]gz)?'" in sql
    assert "[.]jsonl" in _feed("canopy_ticket_lines").copy_sql()


def test_leafledger_lands_order_not_envelope():
    feed = _feed("leafledger_orders")
    assert "_api_page number" in feed.ddl()
    sql = feed.copy_sql()
    assert "select $1:order, $1:page::number, metadata$filename" in sql
    assert feed.prepare is leafledger_unpage


def test_local_dirs_find_nested_partitions(tmp_path):
    for d in ("extract_date=2026-01-01", "extract_date=2026-01-02"):
        (tmp_path / "leafledger/orders" / d).mkdir(parents=True)
        (tmp_path / "leafledger/orders" / d / "orders.jsonl").write_text("{}")
    dirs = _feed("leafledger_orders").local_dirs(tmp_path)
    assert [p.name for p in dirs] == [
        "extract_date=2026-01-01",
        "extract_date=2026-01-02",
    ]
    assert _feed("canopy_tickets").local_dirs(tmp_path) == []


def _write_page(path, page, orders):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"page": page, "next_page": None, "orders": orders}))


def test_leafledger_unpage_one_line_per_order(tmp_path):
    day = tmp_path / "leafledger/api_pages/extract_date=2026-01-01"
    _write_page(day / "page_0001.json", 1, [{"order_id": "a"}, {"order_id": "b"}])
    _write_page(day / "page_0002.json", 2, [{"order_id": "c"}])

    assert leafledger_unpage(tmp_path) == 1
    out = tmp_path / "leafledger/orders/extract_date=2026-01-01/orders.jsonl"
    lines = [json.loads(x) for x in out.read_text().splitlines()]
    assert lines == [
        {"page": 1, "order": {"order_id": "a"}},
        {"page": 1, "order": {"order_id": "b"}},
        {"page": 2, "order": {"order_id": "c"}},
    ]


def test_leafledger_unpage_skips_up_to_date_and_redoes_stale(tmp_path):
    day = tmp_path / "leafledger/api_pages/extract_date=2026-01-01"
    page = day / "page_0001.json"
    _write_page(page, 1, [{"order_id": "a"}])
    assert leafledger_unpage(tmp_path) == 1
    assert leafledger_unpage(tmp_path) == 0  # nothing new

    _write_page(page, 1, [{"order_id": "a"}, {"order_id": "z"}])
    out = tmp_path / "leafledger/orders/extract_date=2026-01-01/orders.jsonl"
    future = out.stat().st_mtime + 10
    os.utime(page, (future, future))  # page re-delivered after last conversion
    assert leafledger_unpage(tmp_path) == 1
    assert len(out.read_text().splitlines()) == 2
