from collections import Counter, defaultdict
from datetime import date

import pytest

from dispensary_pos_analytics.generate.world import (
    WorldConfig,
    holiday_factor,
    simulate,
)


@pytest.fixture(scope="module")
def ds():
    return simulate(WorldConfig(days=28, tickets_per_store_day=40, seed=3))


def test_deterministic():
    cfg = WorldConfig(days=3, tickets_per_store_day=10, seed=9)
    a, b = simulate(cfg), simulate(cfg)
    assert [(s.sale_id, s.total_cents) for s in a.sales] == [
        (s.sale_id, s.total_cents) for s in b.sales
    ]


def test_footprint(ds):
    by_market = Counter((s.market, s.vendor) for s in ds.stores)
    assert by_market == {
        ("CO", "leafledger"): 4,
        ("MI", "leafledger"): 2,
        ("MI", "greentill"): 3,
        ("IL", "greentill"): 2,
        ("IL", "canopy"): 3,
    }


def test_identity_attributes_unique(ds):
    phones = [c.phone for c in ds.customers]
    emails = [c.email.lower() for c in ds.customers]
    assert len(set(phones)) == len(phones)
    assert len(set(emails)) == len(emails)


def test_cross_vendor_share_near_target(ds):
    vendors = defaultdict(set)
    for s in ds.sales:
        if s.customer:
            vendors[s.customer.customer_id].add(s.store.vendor)
    share = sum(len(v) > 1 for v in vendors.values()) / len(vendors)
    # Short window under-counts second-store visits; full year targets ~15%.
    assert 0.03 < share < 0.30


def test_walk_in_share(ds):
    share = sum(s.customer is None for s in ds.sales) / len(ds.sales)
    assert 0.2 < share < 0.35


def test_amounts_are_sane(ds):
    for s in ds.sales:
        assert s.lines
        assert s.subtotal_cents > 0
        assert all(ln.discount_cents <= ln.gross_cents for ln in s.lines)


def test_weekend_busier_than_monday(ds):
    by_dow = Counter(s.local_date().weekday() for s in ds.sales)
    assert by_dow[5] > by_dow[0]


def test_holidays():
    assert holiday_factor(date(2026, 4, 20)) > 2
    assert holiday_factor(date(2025, 11, 26)) > 1.5  # Green Wednesday 2025
    assert holiday_factor(date(2026, 3, 3)) == 1.0
