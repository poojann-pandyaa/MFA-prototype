"""The amount bands the band switch collects by and decides by (see docs/rbi-banded-data-collection.md).

There are always four bands. Each bank chooses where they split (`collection.edgesMinor` in its policy, three edges in paise);
the number of bands never changes. The default, and what every bank had before the edges could be chosen:

  0  Rs 0         to Rs 1,999.99     everyday payments
  1  Rs 2,000     to Rs 9,999.99     bills, EMIs, shopping
  2  Rs 10,000    to Rs 99,999.99    rent, fees, larger transfers
  3  Rs 1,00,000  and above          rare, large payments, where almost all the money at risk is

Each band includes its lower edge and excludes its upper one. The top band always has the strictest gate (`collection.topGate`).

What a bank may choose (checked in check_edges):
  - exactly three edges, in whole rupees, strictly increasing;
  - the first edge at least EDGE_FLOOR_MINOR (Rs 2,000), so the lowest band is never too thin to collect evidence in;
  - the top band starting at or below the platform's ceiling (top_edge_ceiling_minor: Rs 5 lakh unless the platform operator sets
    AMFA_BAND_TOP_CEILING_MINOR), so the largest payments are always under the strictest gate.
A bank's edges never change through a plain policy save: moving an edge goes through its own two-person change, which sorts the
stored rows again and sends every band whose range changed back to the rules (amfa/core/band_gate.py).

A payment's band is the higher of its own band and the band of everything sent in the last 24 hours including it, so splitting
a payment into smaller ones never moves it to a lower band. Anything that cannot be read as an amount is the top band: an unknown
is never treated as a small payment.
"""
from __future__ import annotations

import os
from bisect import bisect_right
from typing import Iterable, Optional

# lower edge of bands 1, 2 and 3, in paise: the default for every bank
EDGES_MINOR: tuple[int, ...] = (2_000_00, 10_000_00, 1_00_000_00)
DEFAULT_EDGES_MINOR = EDGES_MINOR
TOP: int = len(EDGES_MINOR)                       # band 3
BANDS: tuple[int, ...] = tuple(range(TOP + 1))    # 0, 1, 2, 3
LABELS: tuple[str, ...] = ("₹0–2,000", "₹2,000–10,000", "₹10,000–1 lakh", "₹1 lakh and above")
CURRENCY = "INR"
RUPEE = 100
EDGE_FLOOR_MINOR = 2_000_00                       # the first edge may not be lower than Rs 2,000
TOP_CEILING_DEFAULT_MINOR = 5_00_000_00           # the top band may not start above Rs 5 lakh, unless the platform says otherwise


def top_edge_ceiling_minor() -> int:
    """The highest amount, in paise, at which a bank may start its top band. A platform setting, never a bank's. An unreadable
    setting is the default, never "no ceiling"."""
    raw = os.getenv("AMFA_BAND_TOP_CEILING_MINOR", "").strip()
    try:
        value = int(raw) if raw else TOP_CEILING_DEFAULT_MINOR
    except ValueError:
        value = TOP_CEILING_DEFAULT_MINOR
    return value if value > EDGE_FLOOR_MINOR else TOP_CEILING_DEFAULT_MINOR


def check_edges(edges: Iterable[object]) -> tuple[int, ...]:
    """Edges a bank asks to change to, as a tuple, or ValueError saying in plain words what is wrong: check_shape, and the top band
    starting at or below the platform's ceiling. The ceiling is checked only for a change, so a platform lowering it later never
    makes a bank's stored policy unreadable (its bands keep working; its next edge change must fit)."""
    e = check_shape(edges)
    ceiling = top_edge_ceiling_minor()
    if e[-1] > ceiling:
        raise ValueError(f"the top band may not start above {rupees(ceiling)} (the platform's ceiling)")
    return e


def check_shape(edges: Iterable[object]) -> tuple[int, ...]:
    """Three whole-rupee amounts, strictly increasing, the first at least Rs 2,000. ValueError, in plain words, otherwise."""
    e = tuple(edges)
    if len(e) != TOP:
        raise ValueError(f"the band edges must be exactly {TOP} amounts (there are always {TOP + 1} bands)")
    if any(isinstance(x, bool) or not isinstance(x, int) for x in e):
        raise ValueError("each band edge must be a whole number of paise")
    if any(x % RUPEE for x in e):
        raise ValueError("each band edge must be a whole number of rupees")
    if any(b <= a for a, b in zip(e, e[1:])):
        raise ValueError("the band edges must go up: each one higher than the one before")
    if e[0] < EDGE_FLOOR_MINOR:
        raise ValueError(f"the first band edge may not be below {rupees(EDGE_FLOOR_MINOR)}")
    return e


def edges_or_default(edges: Optional[Iterable[object]]) -> tuple[int, ...]:
    """[edges] if they can be read as edges, else the default. For values read back from storage or a request: an unreadable value
    never fails open, because all four bands still exist and the default is what every bank had before it could choose."""
    if edges is None:
        return DEFAULT_EDGES_MINOR
    try:
        e = tuple(edges)
    except TypeError:
        return DEFAULT_EDGES_MINOR
    if len(e) == TOP and all(isinstance(x, int) and not isinstance(x, bool) and x > 0 for x in e) \
            and all(b > a for a, b in zip(e, e[1:])):
        return e
    return DEFAULT_EDGES_MINOR


def _minor(value: object) -> Optional[int]:
    """A non-negative whole number of paise, or None for anything else (bool, float, text, negative)."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def band_of(amount_minor: object, edges: Optional[Iterable[int]] = None) -> int:
    """The band of one amount in paise, by [edges] (a bank's own; None is the default). Unreadable or negative: the top band."""
    m = _minor(amount_minor)
    return TOP if m is None else bisect_right(edges_or_default(edges), m)


def band_for_payment(amount_minor: object, exposure_minor: object, edges: Optional[Iterable[int]] = None) -> int:
    """The band a payment is decided and recorded in: the higher of the payment's own band and the band of the 24-hour total
    (this payment plus everything sent in the 24 hours before it). An unknown total cannot rule out a split payment, so it is
    the top band."""
    return max(band_of(amount_minor, edges), band_of(exposure_minor, edges))


def range_of(band: int, edges: Optional[Iterable[int]] = None) -> tuple[int, Optional[int]]:
    """The band's range in paise: (lower edge, upper edge), the upper one None for the top band. Lower included, upper not."""
    e = edges_or_default(edges)
    return (0, *e)[band], (e[band] if band < TOP else None)


def rupees(minor: int) -> str:
    """An amount the way a bank writes it: "₹2,000", "₹1 lakh", "₹2.5 lakh", "₹1 crore"."""
    r = minor // RUPEE
    if r >= 1_00_00_000 and r % 1_00_000 == 0:
        return f"₹{_trim(r / 1_00_00_000)} crore"
    if r >= 1_00_000 and r % 1_000 == 0:
        return f"₹{_trim(r / 1_00_000)} lakh"
    return "₹" + _indian(r)


def _trim(x: float) -> str:
    return f"{x:.2f}".rstrip("0").rstrip(".")


def _indian(n: int) -> str:
    """Digits grouped the Indian way: 1234567 -> 12,34,567."""
    s = str(n)
    if len(s) <= 3:
        return s
    head, tail, parts = s[:-3], s[-3:], []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    return ",".join([head, *parts, tail])


def labels(edges: Optional[Iterable[int]] = None) -> tuple[str, ...]:
    """The four bands in words, for [edges]. The default edges read exactly as they always have."""
    n = [rupees(x)[1:] for x in edges_or_default(edges)]
    return (f"₹0–{n[0]}", f"₹{n[0]}–{n[1]}", f"₹{n[1]}–{n[2]}", f"₹{n[2]} and above")


def label(band: int, edges: Optional[Iterable[int]] = None) -> str:
    return labels(edges)[band]
