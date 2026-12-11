"""Indian NAQI category for 24-hour PM2.5 (PLAN §5, 6.3). The single source for the API and the
dashboard.

Breakpoints (µg/m³, CPCB NAQI): Good 0–30 · Satisfactory 31–60 · Moderate 61–90 · Poor 91–120 ·
Very Poor 121–250 · Severe > 250. For non-integer values the upper bounds are inclusive
(30.0 is Good, 30.1 is Satisfactory). Colours follow the CPCB colour scheme; `text` is a
readable text colour on that background.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Category:
    name: str
    upper: float  # inclusive upper bound (µg/m³); inf for Severe
    colour: str
    text: str


CATEGORIES: tuple[Category, ...] = (
    Category("Good", 30.0, "#00B050", "#ffffff"),
    Category("Satisfactory", 60.0, "#92D050", "#1a1a1a"),
    Category("Moderate", 90.0, "#FFFF00", "#1a1a1a"),
    Category("Poor", 120.0, "#FF9900", "#1a1a1a"),
    Category("Very Poor", 250.0, "#FF0000", "#ffffff"),
    Category("Severe", math.inf, "#C00000", "#ffffff"),
)
SEVERE_THRESHOLD = 250.0


def category(pm25: float | None) -> Category | None:
    """NAQI category of a 24-hour PM2.5 value; None for missing or negative values."""
    if pm25 is None or (isinstance(pm25, float) and math.isnan(pm25)) or pm25 < 0:
        return None
    for c in CATEGORIES:
        if pm25 <= c.upper:
            return c
    return CATEGORIES[-1]  # unreachable (Severe has an infinite bound)


def category_name(pm25: float | None) -> str | None:
    c = category(pm25)
    return c.name if c else None
