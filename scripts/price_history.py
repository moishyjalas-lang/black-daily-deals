"""Render a product's recorded price history as static HTML. Imported, not run.

THE RULE THIS MODULE EXISTS TO ENFORCE
--------------------------------------
Say nothing until there is something true to say.

The whole value of price history is that every number in it is checkable. A
block that announces "Lowest price: $79.99" on the first day we ever saw a
product is not information -- it is the current price wearing a costume, and
it teaches a reader that our numbers are decoration. One of those on a page
costs more trust than the feature earns.

So the output is graduated by what the data can actually support:

  2+ recorded prices         -> the full block: low, high, and a chart
  1 price, 7+ days of it     -> "held at $X since <date>", which is a real
                                finding a merchant feed never tells anyone
  1 price, under 7 days      -> nothing at all

That middle case is deliberate. "This price has not moved in three weeks" is
genuinely useful to a shopper deciding whether to wait, and it is ours.

NO CLAIM BEYOND THE WINDOW
--------------------------
We say "the lowest we have recorded", never "the lowest ever" or "a 12-month
low". We have not been watching for a year. The block always states the date
tracking began, so the reader can see exactly how much the claim is worth.

The chart is a static SVG built here, at build time. No JavaScript, no
third-party chart library, no network request, nothing to slow the page down.
"""
from __future__ import annotations

from datetime import date, datetime

MIN_POINTS_FOR_HISTORY = 2
MIN_DAYS_FOR_STEADY = 7
MIN_POINTS_FOR_CHART = 3


def _d(s: str) -> date | None:
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def _pretty(s: str) -> str:
    d = _d(s)
    if not d:
        return s
    return f"{d.day} {d.strftime('%B %Y')}"


def _money(v) -> str:
    return f"${float(v):,.2f}"


def _sparkline(points: list, width: int = 520, height: int = 90) -> str:
    """A plain polyline. Dates on the x axis are evenly spaced by index rather
    than by real time: with a handful of irregular points, true time spacing
    collapses them into an unreadable cluster at one edge."""
    vals = [float(p[1]) for p in points]
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1.0
    pad = 10
    w = width - pad * 2
    h = height - pad * 2
    n = len(vals)
    step = w / (n - 1) if n > 1 else 0

    coords = []
    for i, v in enumerate(vals):
        x = pad + i * step
        y = pad + h - ((v - lo) / span) * h
        coords.append((x, y))

    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in coords)
    area = (f"{coords[0][0]:.1f},{height - pad:.1f} " + line +
            f" {coords[-1][0]:.1f},{height - pad:.1f}")
    lx, ly = coords[-1]

    # Mark the lowest recorded point, which is the number a shopper cares about.
    li = vals.index(lo)
    mx, my = coords[li]

    return (
        f'<svg class="ph-chart" viewBox="0 0 {width} {height}" width="100%" '
        f'height="{height}" role="img" '
        f'aria-label="Recorded price from {_money(vals[0])} to {_money(vals[-1])}, '
        f'lowest {_money(lo)}">'
        f'<polygon points="{area}" fill="rgba(213,160,71,.13)"/>'
        f'<polyline points="{line}" fill="none" stroke="#d5a047" '
        f'stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>'
        # Current price first, lowest second: when a product is AT its
        # lowest the two dots coincide, and the low is the fact worth
        # seeing, so it has to be the one drawn on top.
        f'<circle cx="{lx:.1f}" cy="{ly:.1f}" r="3.5" fill="#f4d18b"/>'
        f'<circle cx="{mx:.1f}" cy="{my:.1f}" r="3.5" fill="#7fd18b"/>'
        f"</svg>"
    )


def render(product_id: str, history: dict, today: date | None = None) -> str:
    """HTML for one product's price history, or "" when there is nothing honest
    to say. `history` is the whole data/price-history.json products mapping."""
    rec = (history or {}).get(str(product_id))
    if not rec:
        return ""

    points = [p for p in rec.get("points", [])
              if isinstance(p, (list, tuple)) and len(p) == 2 and _d(p[0])]
    if not points:
        return ""

    first = rec.get("first") or points[0][0]
    today = today or date.today()
    first_d = _d(first)
    days = (today - first_d).days if first_d else 0

    note = ('<p class="ph-note">We save a price every time it changes, and we '
            'only claim what we have actually recorded &mdash; never an '
            '"all-time" low we could not know.</p>')

    # ---- not enough to talk about movement ------------------------------
    if len(points) < MIN_POINTS_FOR_HISTORY:
        if days < MIN_DAYS_FOR_STEADY:
            return ""                      # the honest answer is silence
        held = points[-1][1]
        return (
            '<section class="ph">\n'
            "  <h2>Price history</h2>\n"
            f'  <p class="ph-lead">Unchanged at <strong>{_money(held)}</strong> '
            f"for the {days} days since we started tracking it on "
            f"{_pretty(first)}.</p>\n"
            f"  {note}\n"
            "</section>"
        )

    # ---- the full block --------------------------------------------------
    lo_v, lo_d = (rec.get("lo") or [min(p[1] for p in points), points[0][0]])[:2]
    hi_v, hi_d = (rec.get("hi") or [max(p[1] for p in points), points[0][0]])[:2]
    current = points[-1][1]
    changes = len(points) - 1

    if float(current) <= float(lo_v):
        verdict = ("This is the lowest price we have recorded for it.")
    else:
        gap = float(current) - float(lo_v)
        verdict = (f"That is {_money(gap)} above the lowest we have recorded, "
                   f"which was {_money(lo_v)} on {_pretty(lo_d)}.")

    chart = _sparkline(points) if len(points) >= MIN_POINTS_FOR_CHART else ""

    return (
        '<section class="ph">\n'
        "  <h2>Price history</h2>\n"
        f'  <p class="ph-lead">We have watched this price since '
        f"{_pretty(first)} and recorded "
        f"{changes} change{'s' if changes != 1 else ''}. {verdict}</p>\n"
        f"  {chart}\n"
        '  <div class="ph-figs">\n'
        f'    <div><b>{_money(lo_v)}</b><span>lowest recorded'
        f"<br>{_pretty(lo_d)}</span></div>\n"
        f'    <div><b>{_money(current)}</b><span>price now</span></div>\n'
        f'    <div><b>{_money(hi_v)}</b><span>highest recorded'
        f"<br>{_pretty(hi_d)}</span></div>\n"
        "  </div>\n"
        f"  {note}\n"
        "</section>"
    )


CSS = """
  .ph{margin:30px 0 0;background:var(--card);
      border:1px solid rgba(213,160,71,.22);border-radius:16px;padding:20px 22px;}
  .ph h2{font-family:'Playfair Display',Georgia,serif;color:var(--ivory);
         font-size:20px;margin:0 0 10px;}
  .ph-lead{font-size:15px;margin:0 0 14px;}
  .ph-chart{display:block;margin:4px 0 14px;}
  .ph-figs{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;
           margin-bottom:12px;}
  .ph-figs div{text-align:center;}
  .ph-figs b{display:block;font-family:'Playfair Display',Georgia,serif;
             color:var(--gold2);font-size:21px;line-height:1.15;}
  .ph-figs span{font-size:11.5px;color:var(--muted);line-height:1.35;
                display:block;margin-top:3px;}
  .ph-note{font-size:12px;color:var(--muted);margin:0;}
"""
