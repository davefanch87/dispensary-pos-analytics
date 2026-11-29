"""Generate the README's customer charts as SVG from the dbt marts.

    uv run python scripts/make_charts.py

Writes docs/images/*.svg. Each SVG carries light and dark colors and follows
the viewer's color scheme (GitHub dark mode included). No plotting library:
charts are plain SVG so line widths, bar shapes and spacing are exact.
"""

from __future__ import annotations

from pathlib import Path

from dispensary_pos_analytics.load.connection import connect

OUT = Path(__file__).resolve().parents[1] / "docs" / "images"
MARTS = "dev_marts"

# Reference palette (categorical slots 1-3 + chart chrome), light / dark.
STYLE = """
.bg{fill:#fcfcfb} .ink{fill:#0b0b0b} .ink2{fill:#52514e} .muted{fill:#898781}
.grid{stroke:#e1e0d9;stroke-width:1} .axis{stroke:#c3c2b7;stroke-width:1}
.f1{fill:#2a78d6} .f2{fill:#eb6834} .f3{fill:#1baf7a}
.l1{stroke:#2a78d6} .l2{stroke:#eb6834} .l3{stroke:#1baf7a}
.ring{stroke:#fcfcfb;stroke-width:2}
@media (prefers-color-scheme: dark){
 .bg{fill:#1a1a19} .ink{fill:#f0efec} .ink2{fill:#c3c2b7}
 .grid{stroke:#2c2c2a} .axis{stroke:#383835}
 .f1{fill:#3987e5} .f2{fill:#d95926} .f3{fill:#199e70}
 .l1{stroke:#3987e5} .l2{stroke:#d95926} .l3{stroke:#199e70}
 .ring{stroke:#1a1a19}
}
text{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;font-size:13px}
.title{font-size:15px;font-weight:600}
.line{fill:none;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
"""

W, H = 760, 420


def esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def text(x, y, s, cls="ink2", anchor="start", extra=""):
    return f'<text x="{x:.1f}" y="{y:.1f}" class="{cls}" text-anchor="{anchor}" {extra}>{esc(s)}</text>'


def bar(x, y_top, w, h, cls, r=4):
    """Column with a 4px rounded top (data end) and a square baseline."""
    r = min(r, h, w / 2)
    return (
        f'<path class="{cls}" d="M{x:.1f},{y_top + h:.1f} V{y_top + r:.1f} '
        f"Q{x:.1f},{y_top:.1f} {x + r:.1f},{y_top:.1f} H{x + w - r:.1f} "
        f'Q{x + w:.1f},{y_top:.1f} {x + w:.1f},{y_top + r:.1f} V{y_top + h:.1f} Z"/>'
    )


def legend(x, y, items, kind="bar"):
    """items: [(label, slot)]; swatch beside label, text in ink (never series color)."""
    out = []
    for label, slot in items:
        if kind == "line":
            out.append(
                f'<line x1="{x}" y1="{y - 4}" x2="{x + 16}" y2="{y - 4}" class="line l{slot}"/>'
            )
        else:
            out.append(
                f'<rect x="{x}" y="{y - 10}" width="10" height="10" rx="2" class="f{slot}"/>'
            )
        out.append(text(x + 22, y, label))
        x += 22 + 7.5 * len(label) + 24
    return out


def svg(title, body, label):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" '
        f'height="{H}" role="img" aria-label="{esc(label)}"><style>{STYLE}</style>'
        f'<rect class="bg" width="{W}" height="{H}" rx="8"/>'
        f"{text(24, 32, title, 'ink title')}{''.join(body)}</svg>\n"
    )


def query(cur, sql):
    cur.execute(sql)
    return cur.fetchall()


# --------------------------------------------------------------------------------------
# 1. Retention curves
# --------------------------------------------------------------------------------------
COHORTS = [
    ("2025-12-01", "Dec 2025"),
    ("2026-03-01", "Mar 2026"),
    ("2026-06-01", "Jun 2026"),
]


def retention_chart(cur) -> str:
    rows = query(
        cur,
        f"""
        select to_char(cohort_month, 'YYYY-MM-DD'), months_since_first, retention_rate
        from {MARTS}.mart_customer_cohorts
        where to_char(cohort_month, 'YYYY-MM-DD') in ({",".join(f"'{c}'" for c, _ in COHORTS)})
        order by 1, 2""",
    )
    series = {c: [] for c, _ in COHORTS}
    for cohort, month, rate in rows:
        series[cohort].append((int(month), float(rate)))

    left, right, top, bottom = 64, 150, 92, 52
    pw, ph = W - left - right, H - top - bottom
    max_m = max(m for pts in series.values() for m, _ in pts)

    def px(m, v):
        return left + m / max_m * pw, top + (1 - v) * ph

    body = legend(
        24, 64, [(name, i + 1) for i, (_, name) in enumerate(COHORTS)], "line"
    )
    for v in (0, 0.25, 0.5, 0.75, 1.0):
        _, y = px(0, v)
        body.append(
            f'<line x1="{left}" y1="{y:.1f}" x2="{left + pw}" y2="{y:.1f}" class="{"axis" if v == 0 else "grid"}"/>'
        )
        body.append(text(left - 10, y + 4, f"{v:.0%}", "muted", "end"))
    for m in range(0, max_m + 1, 2):
        x, _ = px(m, 0)
        body.append(text(x, top + ph + 20, str(m), "muted", "middle"))
    body.append(
        text(left + pw / 2, H - 12, "Months since first purchase", "muted", "middle")
    )

    for i, (cohort, name) in enumerate(COHORTS, start=1):
        pts = [px(m, v) for m, v in series[cohort]]
        d = " ".join(
            f"{'M' if j == 0 else 'L'}{x:.1f},{y:.1f}" for j, (x, y) in enumerate(pts)
        )
        body.append(f'<path class="line l{i}" d="{d}"/>')
        (x, y), (last_m, last) = pts[-1], series[cohort][-1]
        body.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" class="f{i} ring"/>')
        label = f"{name} · {last:.0%}"
        if last_m == max_m:  # line reaches the right edge: label beside its end
            body.append(text(x + 10, y + 4, label))
        else:  # other lines continue past this end: label below, with a leader line
            ly = y + 44 + 22 * (i - 1)
            body.append(
                f'<line x1="{x:.1f}" y1="{y + 6:.1f}" x2="{x:.1f}" y2="{ly - 12:.1f}" class="axis"/>'
            )
            body.append(text(x, ly, label, anchor="middle"))

    return svg(
        "Share of new customers still buying, by first-purchase month",
        body,
        "Line chart of monthly retention for three customer cohorts",
    )


# --------------------------------------------------------------------------------------
# 2. Cross-vendor vs single-vendor customers (two small panels, own scales)
# --------------------------------------------------------------------------------------
def cross_vendor_chart(cur) -> str:
    (rows,) = [
        query(
            cur,
            f"""
        select
            count_if(not is_cross_vendor) / count(*),
            count_if(is_cross_vendor) / count(*),
            sum(iff(not is_cross_vendor, lifetime_revenue, 0)) / sum(lifetime_revenue),
            sum(iff(is_cross_vendor, lifetime_revenue, 0)) / sum(lifetime_revenue),
            avg(iff(not is_cross_vendor, lifetime_revenue, null)),
            avg(iff(is_cross_vendor, lifetime_revenue, null))
        from {MARTS}.dim_customers""",
        )[0]
    ]
    cust_s, cust_x, rev_s, rev_x, ltv_s, ltv_x = (float(v) for v in rows)

    top, bottom = 104, 60
    ph = H - top - bottom
    base = top + ph
    body = legend(24, 64, [("Single POS vendor", 1), ("Shops across POS vendors", 2)])

    def panel(x0, width, subtitle, groups, vmax, fmt):
        out = [text(x0, top - 16, subtitle, "ink2", extra='font-weight="600"')]
        out.append(
            f'<line x1="{x0}" y1="{base}" x2="{x0 + width}" y2="{base}" class="axis"/>'
        )
        slot_w = width / len(groups)
        for gi, (label, values) in enumerate(groups):
            cx = x0 + slot_w * (gi + 0.5)
            bw, gap = 24, 20  # room for each bar's value label
            start = cx - (len(values) * bw + (len(values) - 1) * gap) / 2
            for si, v in enumerate(values):
                h = v / vmax * (ph - 24)
                bx = start + si * (bw + gap)
                out.append(bar(bx, base - h, bw, h, f"f{si + 1}"))
                out.append(text(bx + bw / 2, base - h - 8, fmt(v), "ink", "middle"))
            out.append(text(cx, base + 22, label, "muted", "middle"))
        return out

    body += panel(
        24,
        400,
        "Share of customers vs share of revenue",
        [("Customers", [cust_s, cust_x]), ("Revenue", [rev_s, rev_x])],
        1.0,
        lambda v: f"{v:.0%}",
    )
    body += panel(
        470,
        266,
        "Average lifetime revenue",
        [("Per customer", [ltv_s, ltv_x])],
        max(ltv_s, ltv_x),
        lambda v: f"${v:,.0f}",
    )
    return svg(
        "Customers who shop across POS vendors are worth more",
        body,
        "Bar charts comparing cross-vendor and single-vendor customers",
    )


# --------------------------------------------------------------------------------------
# 3. Customers vs revenue by visit frequency
# --------------------------------------------------------------------------------------
BUCKETS = ["1", "2–3", "4–10", "11–25", "26+"]


def frequency_chart(cur) -> str:
    rows = query(
        cur,
        f"""
        with b as (
            select
                case when lifetime_orders = 1 then 0 when lifetime_orders <= 3 then 1
                     when lifetime_orders <= 10 then 2 when lifetime_orders <= 25 then 3
                     else 4 end as bucket,
                lifetime_revenue
            from {MARTS}.dim_customers
        )
        select bucket, count(*) / sum(count(*)) over (),
               sum(lifetime_revenue) / sum(sum(lifetime_revenue)) over ()
        from b group by 1 order by 1""",
    )
    data = [(float(c), float(r)) for _, c, r in rows]

    left, right, top, bottom = 64, 24, 92, 60
    pw, ph = W - left - right, H - top - bottom
    base = top + ph
    vmax = 0.5
    body = legend(24, 64, [("Share of customers", 1), ("Share of revenue", 2)])
    for v in (0, 0.1, 0.2, 0.3, 0.4, 0.5):
        y = base - v / vmax * ph
        body.append(
            f'<line x1="{left}" y1="{y:.1f}" x2="{left + pw}" y2="{y:.1f}" class="{"axis" if v == 0 else "grid"}"/>'
        )
        body.append(text(left - 10, y + 4, f"{v:.0%}", "muted", "end"))
    slot_w = pw / len(BUCKETS)
    for i, (label, (cust, rev)) in enumerate(zip(BUCKETS, data, strict=True)):
        cx = left + slot_w * (i + 0.5)
        for si, v in enumerate((cust, rev)):
            h = v / vmax * ph
            bx = cx - 25 + si * 26
            body.append(bar(bx, base - h, 24, h, f"f{si + 1}"))
            if label == "26+":  # label only the bucket the story is about
                body.append(text(bx + 12, base - h - 8, f"{v:.0%}", "ink", "middle"))
        body.append(text(cx, base + 22, label, "muted", "middle"))
    body.append(
        text(left + pw / 2, H - 12, "Lifetime visits per customer", "muted", "middle")
    )
    return svg(
        "Regulars are a small share of customers but most of the revenue",
        body,
        "Grouped column chart of customer and revenue share by visit frequency",
    )


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with connect(query_tag="readme_charts") as conn, conn.cursor() as cur:
        charts = {
            "customer_retention.svg": retention_chart(cur),
            "cross_vendor_customers.svg": cross_vendor_chart(cur),
            "visit_frequency.svg": frequency_chart(cur),
        }
    for name, content in charts.items():
        (OUT / name).write_text(content)
        print(f"wrote {OUT / name}")


if __name__ == "__main__":
    main()
