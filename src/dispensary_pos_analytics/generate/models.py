"""Canonical (vendor-neutral) sales model.

Every vendor writer renders the same canonical sales into its own feed format,
so the "truth" is known and the dbt pipeline can be checked against it.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

VENDORS = ("leafledger", "greentill", "canopy")


def round_half_up(value: Decimal | float) -> int:
    """Round to the nearest integer, halves away from zero (POS-style)."""
    return int(Decimal(str(value)).quantize(Decimal(1), rounding=ROUND_HALF_UP))


@dataclass(slots=True)
class Store:
    store_id: str  # canonical id
    vendor: str
    vendor_store_code: str
    market: str  # state code
    timezone: str  # IANA name
    tax_rates: dict[str, float]  # e.g. {"state_excise": 0.15, "sales": 0.029}
    name: str = ""
    city: str = ""
    license_number: str = ""

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    @property
    def total_tax_rate(self) -> float:
        return sum(self.tax_rates.values())


@dataclass(slots=True)
class Product:
    product_id: str  # canonical / master catalog id
    sku: str
    name: str
    category: str  # flower | preroll | vape | edible | concentrate
    unit_price_cents: int  # list price before market adjustment
    weight_g: float | None = None
    thc_mg: int | None = None  # edibles
    strain: str | None = None
    thc_pct: float | None = None
    brand: str | None = None


@dataclass(slots=True)
class Customer:
    customer_id: int  # canonical person id (ground truth for identity matching)
    first_name: str
    last_name: str
    email: str
    phone: str  # 10 digits, US
    dob: date
    # Attribute changes over time: (effective date, {field: new value}), sorted.
    history: list[tuple[date, dict[str, str]]] = field(default_factory=list)

    def as_of(self, d: date) -> Customer:
        """The customer's details as a POS would have seen them on date d."""
        if not self.history:
            return self
        changes: dict[str, str] = {}
        for effective, delta in self.history:
            if effective > d:
                break
            changes.update(delta)
        return replace(self, **changes) if changes else self


@dataclass(slots=True)
class SaleLine:
    product: Product
    qty: int
    unit_price_cents: int
    discount_cents: int = 0
    discount_code: str | None = None

    @property
    def gross_cents(self) -> int:
        return self.qty * self.unit_price_cents

    @property
    def net_cents(self) -> int:
        return self.gross_cents - self.discount_cents


@dataclass(slots=True)
class Sale:
    sale_id: str  # canonical id
    store: Store
    sold_at: datetime  # timezone-aware, UTC
    lines: list[SaleLine]
    customer: Customer | None = None  # None = walk-in
    order_discount_cents: int = 0
    order_discount_code: str | None = None
    payment_method: str = "cash"
    voided_at: datetime | None = None  # UTC
    refunded_at: datetime | None = None  # UTC (full refund)

    @property
    def subtotal_cents(self) -> int:
        """Pre-tax, after line and order discounts."""
        return sum(line.net_cents for line in self.lines) - self.order_discount_cents

    @property
    def discount_cents(self) -> int:
        return (
            sum(line.discount_cents for line in self.lines) + self.order_discount_cents
        )

    @property
    def taxes(self) -> dict[str, int]:
        sub = Decimal(self.subtotal_cents)
        return {
            kind: round_half_up(sub * Decimal(str(rate)))
            for kind, rate in self.store.tax_rates.items()
        }

    @property
    def tax_cents(self) -> int:
        return sum(self.taxes.values())

    @property
    def total_cents(self) -> int:
        return self.subtotal_cents + self.tax_cents

    @property
    def final_status(self) -> str:
        if self.voided_at:
            return "voided"
        if self.refunded_at:
            return "refunded"
        return "completed"

    def local_date(self, ts: datetime | None = None) -> date:
        return (ts or self.sold_at).astimezone(self.store.tz).date()

    def customer_as_seen(self) -> Customer | None:
        """Customer details as recorded at the time of sale."""
        return self.customer.as_of(self.local_date()) if self.customer else None


@dataclass
class Dataset:
    stores: list[Store]
    products: list[Product]
    customers: list[Customer]
    sales: list[Sale] = field(default_factory=list)

    def sales_for(self, vendor: str) -> list[Sale]:
        return sorted(
            (s for s in self.sales if s.store.vendor == vendor), key=lambda s: s.sold_at
        )
