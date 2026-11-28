"""Simulated world: stores, product catalog, customer pool, and a year of sales.

This is the ground truth. Vendor writers render it into messy feeds; the dbt
pipeline is later validated against it.
"""

from __future__ import annotations

import bisect
import itertools
import random
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta

from faker import Faker

from .models import Customer, Dataset, Product, Sale, SaleLine, Store

# --------------------------------------------------------------------------------------
# Markets & stores
# --------------------------------------------------------------------------------------

MARKETS = {
    "CO": {
        "timezone": "America/Denver",
        "tax": {"state_excise": 0.15, "sales": 0.029, "local": 0.04},
        "price_mult": 0.85,
        "area_codes": ["303", "720", "719", "970"],
    },
    "MI": {
        "timezone": "America/Detroit",
        "tax": {"state_excise": 0.10, "sales": 0.06},
        "price_mult": 0.75,
        "area_codes": ["313", "248", "517", "616", "734"],
    },
    "IL": {
        "timezone": "America/Chicago",
        "tax": {"state_excise": 0.10, "sales": 0.0625, "local": 0.03},
        "price_mult": 1.25,
        "area_codes": ["312", "773", "630", "847", "708"],
    },
}

# (store_id, vendor, vendor_store_code, name, city, market, relative size)
# Sizes average ~0.83 so 14 stores x 400 tickets/day ~= 1.7M tickets/year.
STORE_PLAN = [
    (
        "ll_den_01",
        "leafledger",
        "ll_den_01",
        "Mile High Leaf - LoDo",
        "Denver",
        "CO",
        1.2,
    ),
    (
        "ll_den_02",
        "leafledger",
        "ll_den_02",
        "Mile High Leaf - Highlands",
        "Denver",
        "CO",
        0.9,
    ),
    (
        "ll_bou_01",
        "leafledger",
        "ll_bou_01",
        "Flatirons Cannabis Co.",
        "Boulder",
        "CO",
        0.8,
    ),
    (
        "ll_cos_01",
        "leafledger",
        "ll_cos_01",
        "Pikes Peak Provisions",
        "Colorado Springs",
        "CO",
        0.7,
    ),
    (
        "ll_det_01",
        "leafledger",
        "ll_det_01",
        "Motor City Botanicals",
        "Detroit",
        "MI",
        1.1,
    ),
    (
        "ll_ann_01",
        "leafledger",
        "ll_ann_01",
        "Huron Valley Herb",
        "Ann Arbor",
        "MI",
        0.8,
    ),
    (
        "gt_lan_01",
        "greentill",
        "GT-LAN-1",
        "Capitol Greens - East",
        "Lansing",
        "MI",
        0.8,
    ),
    (
        "gt_lan_02",
        "greentill",
        "GT-LAN-2",
        "Capitol Greens - West",
        "Lansing",
        "MI",
        0.6,
    ),
    (
        "gt_det_01",
        "greentill",
        "GT-DET-1",
        "Capitol Greens - Midtown",
        "Detroit",
        "MI",
        0.9,
    ),
    (
        "gt_chi_01",
        "greentill",
        "GT-CHI-1",
        "Lakeshore Leaf - River North",
        "Chicago",
        "IL",
        1.0,
    ),
    (
        "gt_nap_01",
        "greentill",
        "GT-NAP-1",
        "Lakeshore Leaf - Naperville",
        "Naperville",
        "IL",
        0.6,
    ),
    (
        "cnp_chi_01",
        "canopy",
        "CNP-CHI-01",
        "Prairie Dispensary - Loop",
        "Chicago",
        "IL",
        1.0,
    ),
    (
        "cnp_chi_03",
        "canopy",
        "CNP-CHI-03",
        "Prairie Dispensary - Wicker Park",
        "Chicago",
        "IL",
        0.8,
    ),
    (
        "cnp_evn_01",
        "canopy",
        "CNP-EVN-01",
        "Prairie Dispensary - Evanston",
        "Evanston",
        "IL",
        0.6,
    ),
]

LICENSE_FORMATS = {"CO": "402R-{:05d}", "MI": "AU-R-{:06d}", "IL": "284.{:06d}-AUDO"}

# --------------------------------------------------------------------------------------
# Catalog
# --------------------------------------------------------------------------------------

STRAINS = [
    "Blue Dream",
    "Gorilla Glue #4",
    "Sour Diesel",
    "Wedding Cake",
    "Gelato",
    "Girl Scout Cookies",
    "Pineapple Express",
    "OG Kush",
    "Granddaddy Purple",
    "Jack Herer",
    "Northern Lights",
    "Green Crack",
    "White Widow",
    "Durban Poison",
    "Zkittlez",
    "Runtz",
    "Ice Cream Cake",
    "Purple Punch",
    "MAC 1",
    "Do-Si-Dos",
    "Strawberry Cough",
    "Tangie",
    "Bubba Kush",
    "Lemon Haze",
    "Apple Fritter",
    "Cereal Milk",
    "Biscotti",
    "Sundae Driver",
    "Super Lemon Haze",
    "Chemdawg",
    "AK-47",
    "Trainwreck",
    "Maui Wowie",
    "Cherry Pie",
    "Headband",
    "Animal Mints",
    "Gary Payton",
    "Mimosa",
    "Jealousy",
    "Black Cherry Punch",
]
EDIBLE_BRANDS = ["Sunny Bites", "Hearth & Hemp", "Wildcraft", "Moonbeam"]
EDIBLE_ITEMS = [
    ("Gummies", ["Mango", "Watermelon", "Sour Apple", "Blackberry", "Peach"]),
    ("Chocolate Bar", ["Dark", "Milk", "Mint"]),
    ("Mints", ["Peppermint", "Cinnamon"]),
]
CONCENTRATE_TYPES = ["Live Resin", "Shatter", "Budder", "Live Rosin"]
FLOWER_SIZES = {1.0: 0.32, 3.5: 1.0, 7.0: 1.8, 14.0: 3.2, 28.0: 5.6}  # price vs eighth

CATEGORY_WEIGHTS = {
    "flower": 0.40,
    "vape": 0.18,
    "edible": 0.17,
    "preroll": 0.15,
    "concentrate": 0.10,
}

# --------------------------------------------------------------------------------------
# Behaviour
# --------------------------------------------------------------------------------------

DOW_FACTOR = [0.85, 0.85, 0.9, 1.0, 1.25, 1.25, 0.9]  # Mon..Sun
HOUR_WEIGHTS = {
    9: 2,
    10: 4,
    11: 6,
    12: 8,
    13: 7,
    14: 7,
    15: 8,
    16: 10,
    17: 12,
    18: 11,
    19: 9,
    20: 6,
}
DAILY_DEALS = {  # weekday -> (category, code)
    0: ("concentrate", "WAXMONDAY"),
    1: ("preroll", "PREROLLTUES"),
    2: ("edible", "EDIBLEWED"),
    3: ("vape", "VAPETHURS"),
    4: ("flower", "FLOWERFRI"),
}
LINE_COUNT_WEIGHTS = [(1, 45), (2, 30), (3, 15), (4, 7), (5, 3)]
PAYMENT_WEIGHTS = [("cash", 40), ("debit", 45), ("cashless_atm", 15)]
SEGMENTS = [  # (name, share, relative visit rate)
    ("weekly", 0.08, 45.0),
    ("biweekly", 0.17, 22.0),
    ("monthly", 0.35, 10.0),
    ("occasional", 0.40, 3.0),
]


def holiday_factor(d: date) -> float:
    if (d.month, d.day) == (4, 20):
        return 2.5
    if d.month == 11 and d.weekday() == 2 and 21 <= d.day <= 27:  # "Green Wednesday"
        return 1.8
    if (d.month, d.day) in {(12, 31), (7, 3)}:
        return 1.35
    if (d.month, d.day) in {(12, 25), (1, 1)}:
        return 0.6
    return 1.0


def season_factor(d: date) -> float:
    return {6: 1.05, 7: 1.07, 8: 1.05, 1: 0.92, 2: 0.94}.get(d.month, 1.0)


# --------------------------------------------------------------------------------------
# Config & internal state
# --------------------------------------------------------------------------------------


@dataclass
class WorldConfig:
    start: date = date(2025, 11, 1)
    days: int = 365
    tickets_per_store_day: float = 400.0
    walk_in_share: float = 0.25
    second_store_share: float = 0.45
    cross_vendor_given_second: float = 0.5
    void_rate: float = 0.015
    refund_rate: float = 0.006
    new_customer_share: float = 0.40  # first visit falls inside the window
    churn_share: float = 0.20
    attribute_change_share: float = 0.05
    avg_visits_per_customer: float = 10.0
    store_ids: list[str] | None = None  # subset of STORE_PLAN; None = all
    seed: int = 42

    @property
    def end(self) -> date:
        return self.start + timedelta(days=self.days - 1)


@dataclass(slots=True)
class Shopper:
    customer: Customer
    market: str
    stores: list[str]  # home first
    rate: float
    active_from: date
    active_to: date
    fav_category: str
    is_veteran: bool
    is_new: bool  # first ever purchase falls in the window
    has_purchased: bool = False


@dataclass
class _StoreState:
    store: Store
    size: float
    shoppers: list[Shopper] = field(default_factory=list)
    cum_weights: list[float] = field(default_factory=list)


# --------------------------------------------------------------------------------------
# Builders
# --------------------------------------------------------------------------------------


def build_stores(cfg: WorldConfig, rng: random.Random) -> list[tuple[Store, float]]:
    out = []
    for sid, vendor, code, name, city, market, size in STORE_PLAN:
        if cfg.store_ids and sid not in cfg.store_ids:
            continue
        m = MARKETS[market]
        out.append(
            (
                Store(
                    store_id=sid,
                    vendor=vendor,
                    vendor_store_code=code,
                    market=market,
                    timezone=m["timezone"],
                    tax_rates=dict(m["tax"]),
                    name=name,
                    city=city,
                    license_number=LICENSE_FORMATS[market].format(
                        rng.randint(100, 99999)
                    ),
                ),
                size,
            )
        )
    return out


def _abbr(text: str) -> str:
    words = [w for w in text.replace("#", "").replace("-", " ").split() if w]
    return "".join(w[0] if not w.isdigit() else w for w in words).upper()


def build_catalog(rng: random.Random) -> tuple[list[Product], dict[str, float]]:
    """Return products and a popularity weight per product_id."""
    products: list[Product] = []
    popularity: dict[str, float] = {}
    skus: set[str] = set()

    def add(sku_base: str, **kw) -> None:
        sku, n = sku_base, 1
        while sku in skus:
            n += 1
            sku = f"{sku_base}{n}"
        skus.add(sku)
        p = Product(product_id=f"prd_{len(products) + 1:04d}", sku=sku, **kw)
        products.append(p)
        popularity[p.product_id] = rng.paretovariate(1.3)

    for strain in STRAINS:
        thc = round(rng.uniform(16, 30), 1)
        eighth = rng.randint(30, 55) * 100
        for size, mult in FLOWER_SIZES.items():
            if (
                size != 3.5
                and rng.random() > {1.0: 0.5, 7.0: 0.5, 14.0: 0.25, 28.0: 0.3}[size]
            ):
                continue
            add(
                f"{_abbr(strain)}-{size:g}G-FLW",
                name=strain,
                category="flower",
                unit_price_cents=round(eighth * mult / 100) * 100,
                weight_g=size,
                strain=strain,
                thc_pct=thc,
            )

    for strain in rng.sample(STRAINS, 25):
        thc = round(rng.uniform(16, 28), 1)
        add(
            f"{_abbr(strain)}-1G-PRL",
            name=f"{strain} Pre-Roll",
            category="preroll",
            unit_price_cents=rng.randint(8, 14) * 100,
            weight_g=1.0,
            strain=strain,
            thc_pct=thc,
        )
        if rng.random() < 0.4:
            add(
                f"{_abbr(strain)}-5PK-PRL",
                name=f"{strain} Pre-Roll 5pk",
                category="preroll",
                unit_price_cents=rng.randint(25, 40) * 100,
                weight_g=2.5,
                strain=strain,
                thc_pct=thc,
            )

    for strain in rng.sample(STRAINS, 20):
        thc = round(rng.uniform(80, 92), 1)
        add(
            f"{_abbr(strain)}-05G-VAP",
            name=f"{strain} Cart",
            category="vape",
            unit_price_cents=rng.randint(25, 40) * 100,
            weight_g=0.5,
            strain=strain,
            thc_pct=thc,
        )
        if rng.random() < 0.5:
            add(
                f"{_abbr(strain)}-1G-VAP",
                name=f"{strain} Cart",
                category="vape",
                unit_price_cents=rng.randint(40, 65) * 100,
                weight_g=1.0,
                strain=strain,
                thc_pct=thc,
            )

    for brand in EDIBLE_BRANDS:
        for item, flavors in EDIBLE_ITEMS:
            for flavor in rng.sample(flavors, k=max(1, len(flavors) - 1)):
                add(
                    f"{_abbr(brand)}-{_abbr(flavor)}{_abbr(item)}-100-EDB",
                    name=f"{brand} {flavor} {item}",
                    category="edible",
                    unit_price_cents=rng.randint(15, 25) * 100,
                    thc_mg=100,
                    brand=brand,
                )

    for strain in rng.sample(STRAINS, 18):
        ctype = rng.choice(CONCENTRATE_TYPES)
        add(
            f"{_abbr(strain)}-{_abbr(ctype)}-1G-CON",
            name=f"{strain} {ctype}",
            category="concentrate",
            unit_price_cents=rng.randint(30, 70) * 100,
            weight_g=1.0,
            strain=strain,
            thc_pct=round(rng.uniform(65, 85), 1),
        )

    return products, popularity


class _Identity:
    """Unique phones/emails for the customer pool."""

    def __init__(self, fake: Faker, rng: random.Random):
        self.fake, self.rng = fake, rng
        self.phones: set[str] = set()
        self.emails: set[str] = set()

    def phone(self, market: str) -> str:
        while True:
            p = (
                f"{self.rng.choice(MARKETS[market]['area_codes'])}"
                f"{self.rng.randint(200, 999)}{self.rng.randint(0, 9999):04d}"
            )
            if p not in self.phones:
                self.phones.add(p)
                return p

    def email(self, first: str, last: str) -> str:
        while True:
            style = self.rng.random()
            local = (
                f"{first}.{last}"
                if style < 0.4
                else f"{first[0]}{last}"
                if style < 0.7
                else f"{first}{last[:3]}"
            )
            local += str(self.rng.randint(1, 999)) if self.rng.random() < 0.7 else ""
            e = f"{local}@{self.fake.free_email_domain()}".replace("'", "").replace(
                " ", ""
            )
            if e.lower() not in self.emails:
                self.emails.add(e.lower())
                return e


def build_shoppers(
    cfg: WorldConfig, stores: list[tuple[Store, float]], rng: random.Random, fake: Faker
) -> list[Shopper]:
    expected_tickets = (
        sum(size for _, size in stores) * cfg.tickets_per_store_day * cfg.days
    )
    n = max(
        50,
        int(expected_tickets * (1 - cfg.walk_in_share) / cfg.avg_visits_per_customer),
    )

    by_market: dict[str, list[tuple[Store, float]]] = {}
    for s, size in stores:
        by_market.setdefault(s.market, []).append((s, size))
    markets = list(by_market)
    market_w = [sum(sz for _, sz in by_market[m]) for m in markets]

    ident = _Identity(fake, rng)
    seg_names = [s[0] for s in SEGMENTS]
    seg_w = [s[1] for s in SEGMENTS]
    seg_rate = {s[0]: s[2] for s in SEGMENTS}
    cats, cat_w = list(CATEGORY_WEIGHTS), list(CATEGORY_WEIGHTS.values())

    shoppers = []
    for cid in range(1, n + 1):
        market = rng.choices(markets, market_w)[0]
        local = by_market[market]
        home = rng.choices(local, [sz for _, sz in local])[0][0]
        store_ids = [home.store_id]
        if len(local) > 1 and rng.random() < cfg.second_store_share:
            others = [s for s, _ in local if s.store_id != home.store_id]
            cross = [s for s in others if s.vendor != home.vendor]
            pool = (
                cross
                if cross and rng.random() < cfg.cross_vendor_given_second
                else others
            )
            store_ids.append(rng.choice(pool).store_id)

        first, last = fake.first_name(), fake.last_name()
        customer = Customer(
            customer_id=cid,
            first_name=first,
            last_name=last,
            email=ident.email(first, last),
            phone=ident.phone(market),
            dob=fake.date_of_birth(minimum_age=21, maximum_age=80),
        )

        is_new = rng.random() < cfg.new_customer_share
        active_from = (
            (cfg.start + timedelta(days=rng.randrange(cfg.days)))
            if is_new
            else cfg.start
        )
        active_to = cfg.end
        if rng.random() < cfg.churn_share:
            remaining = (cfg.end - active_from).days
            if remaining > 0:
                active_to = active_from + timedelta(days=rng.randrange(remaining))

        if rng.random() < cfg.attribute_change_share:
            span = (active_to - active_from).days
            if span > 1:
                when = active_from + timedelta(days=rng.randint(1, span))
                kind = rng.random()
                if kind < 0.45:
                    delta = {"email": ident.email(first, last)}
                elif kind < 0.8:
                    delta = {"phone": ident.phone(market)}
                else:
                    new_last = fake.last_name()
                    delta = {
                        "last_name": new_last,
                        "email": ident.email(first, new_last),
                    }
                customer.history.append((when, delta))

        segment = rng.choices(seg_names, seg_w)[0]
        shoppers.append(
            Shopper(
                customer=customer,
                market=market,
                stores=store_ids,
                rate=seg_rate[segment] * rng.uniform(0.7, 1.3),
                active_from=active_from,
                active_to=active_to,
                fav_category=rng.choices(cats, cat_w)[0],
                is_veteran=rng.random() < 0.06,
                is_new=is_new,
            )
        )
    return shoppers


# --------------------------------------------------------------------------------------
# Sales simulation
# --------------------------------------------------------------------------------------


class _Basket:
    def __init__(self, products: list[Product], popularity: dict[str, float]):
        self.by_cat: dict[str, list[Product]] = {}
        for p in products:
            self.by_cat.setdefault(p.category, []).append(p)
        self.cum = {
            c: list(itertools.accumulate(popularity[p.product_id] for p in ps))
            for c, ps in self.by_cat.items()
        }
        self.cats = list(CATEGORY_WEIGHTS)
        self.cat_cum = list(itertools.accumulate(CATEGORY_WEIGHTS.values()))

    def pick(self, rng: random.Random, fav: str | None) -> Product:
        cat = (
            fav
            if fav and rng.random() < 0.5
            else rng.choices(self.cats, cum_weights=self.cat_cum)[0]
        )
        return rng.choices(self.by_cat[cat], cum_weights=self.cum[cat])[0]


def _pick_shopper(rng: random.Random, st: _StoreState, day: date) -> Shopper | None:
    if not st.shoppers:
        return None
    total = st.cum_weights[-1]
    for _ in range(8):  # rejection-sample shoppers who are active today
        sh = st.shoppers[bisect.bisect_left(st.cum_weights, rng.random() * total)]
        if sh.active_from <= day <= sh.active_to:
            return sh
    return None


def simulate(cfg: WorldConfig | None = None) -> Dataset:
    cfg = cfg or WorldConfig()
    rng = random.Random(cfg.seed)
    fake = Faker("en_US")
    fake.seed_instance(cfg.seed)

    stores = build_stores(cfg, rng)
    products, popularity = build_catalog(rng)
    shoppers = build_shoppers(cfg, stores, rng, fake)
    basket = _Basket(products, popularity)

    states = {s.store_id: _StoreState(s, size) for s, size in stores}
    for sh in shoppers:
        for i, sid in enumerate(sh.stores):
            states[sid].shoppers.append(sh)
            states[sid].cum_weights.append(
                sh.rate * (0.8 if i == 0 or len(sh.stores) == 1 else 0.2)
            )
    for st in states.values():
        st.cum_weights = list(itertools.accumulate(st.cum_weights))

    prices = {
        (m, p.product_id): round(p.unit_price_cents * MARKETS[m]["price_mult"] / 50)
        * 50
        for m in MARKETS
        for p in products
    }
    hours, hour_w = list(HOUR_WEIGHTS), list(HOUR_WEIGHTS.values())
    pay, pay_w = [p for p, _ in PAYMENT_WEIGHTS], [w for _, w in PAYMENT_WEIGHTS]
    n_lines, n_lines_w = (
        [n for n, _ in LINE_COUNT_WEIGHTS],
        [w for _, w in LINE_COUNT_WEIGHTS],
    )

    sales: list[Sale] = []
    seq = 0
    for offset in range(cfg.days):
        day = cfg.start + timedelta(days=offset)
        demand = DOW_FACTOR[day.weekday()] * holiday_factor(day) * season_factor(day)
        deal = DAILY_DEALS.get(day.weekday())
        for st in states.values():
            store = st.store
            mean = cfg.tickets_per_store_day * st.size * demand
            count = max(0, round(rng.gauss(mean, mean**0.5)))
            tz = store.tz
            for _ in range(count):
                seq += 1
                local = datetime.combine(
                    day,
                    time(
                        rng.choices(hours, hour_w)[0],
                        rng.randrange(60),
                        rng.randrange(60),
                    ),
                    tzinfo=tz,
                )
                sold_at = local.astimezone(UTC)

                shopper = (
                    None
                    if rng.random() < cfg.walk_in_share
                    else _pick_shopper(rng, st, day)
                )

                lines: dict[str, SaleLine] = {}
                for _ in range(rng.choices(n_lines, n_lines_w)[0]):
                    p = basket.pick(rng, shopper.fav_category if shopper else None)
                    if p.product_id in lines:
                        lines[p.product_id].qty += 1
                        continue
                    qty = 1 if rng.random() < 0.88 else rng.choice([2, 2, 3])
                    lines[p.product_id] = SaleLine(
                        p, qty, prices[(store.market, p.product_id)]
                    )

                for line in lines.values():
                    if deal and line.product.category == deal[0] and rng.random() < 0.6:
                        line.discount_cents = round(line.gross_cents * 0.15)
                        line.discount_code = deal[1]
                    elif shopper and rng.random() < 0.05:
                        line.discount_cents = round(line.gross_cents * 0.10)
                        line.discount_code = "LOYALTY10"

                sale = Sale(
                    sale_id=f"S{seq:08d}",
                    store=store,
                    sold_at=sold_at,
                    lines=list(lines.values()),
                    customer=shopper.customer if shopper else None,
                    payment_method=rng.choices(pay, pay_w)[0],
                )
                net = sum(ln.net_cents for ln in sale.lines)
                if shopper and shopper.is_new and not shopper.has_purchased:
                    sale.order_discount_cents, sale.order_discount_code = (
                        round(net * 0.20),
                        "FTP20",
                    )
                elif shopper and shopper.is_veteran:
                    sale.order_discount_cents, sale.order_discount_code = (
                        round(net * 0.10),
                        "VETERAN10",
                    )
                elif net >= 3000 and rng.random() < 0.04:
                    sale.order_discount_cents, sale.order_discount_code = 500, "FIVEOFF"
                if shopper:
                    shopper.has_purchased = True

                roll = rng.random()
                if roll < cfg.void_rate:
                    sale.voided_at = sold_at + timedelta(minutes=rng.randint(1, 20))
                elif roll < cfg.void_rate + cfg.refund_rate:
                    sale.refunded_at = sold_at + timedelta(
                        days=rng.randint(1, 7), minutes=rng.randint(0, 600)
                    )
                sales.append(sale)

    return Dataset(
        stores=[s for s, _ in stores],
        products=products,
        customers=[sh.customer for sh in shoppers],
        sales=sales,
    )
