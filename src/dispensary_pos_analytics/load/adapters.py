"""Vendor adapters: turn what a vendor delivers into landing files at record grain.

Adapters change *structure only* (unwrap transport envelopes, one record per
line). They never parse, clean, or rename fields; that is dbt's job.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

log = logging.getLogger(__name__)

LEAFLEDGER_PAGES = "leafledger/api_pages"
LEAFLEDGER_ORDERS = "leafledger/orders"


def leafledger_unpage(root: Path) -> int:
    """Unwrap LeafLedger API pages into one order version per JSON line.

    root/leafledger/api_pages/extract_date=D/page_NNNN.json
      -> root/leafledger/orders/extract_date=D/orders.jsonl

    Each line is {"page": n, "order": {...}}; the loader lands `order` untouched
    as VARIANT and keeps `page` as a lineage column. Extract dates whose output
    is already newer than every input page are skipped. Returns dates converted.
    """
    src_root = root / LEAFLEDGER_PAGES
    if not src_root.exists():
        return 0
    converted = 0
    for src_dir in sorted(p for p in src_root.iterdir() if p.is_dir()):
        pages = sorted(src_dir.glob("page_*.json"))
        if not pages:
            continue
        out = root / LEAFLEDGER_ORDERS / src_dir.name / "orders.jsonl"
        if out.exists() and out.stat().st_mtime >= max(
            p.stat().st_mtime for p in pages
        ):
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".jsonl.tmp")
        with tmp.open("w") as f:
            for page_path in pages:
                page = json.loads(page_path.read_text())
                for order in page["orders"]:
                    f.write(json.dumps({"page": page["page"], "order": order}) + "\n")
        tmp.replace(out)  # atomic: never leave a half-written landing file
        converted += 1
    log.info("leafledger adapter: %d extract dates converted", converted)
    return converted
