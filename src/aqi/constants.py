"""Project-wide constants (definitions in docs/PLAN.md §5)."""

from datetime import timedelta, timezone

# Study area bounding box: (west, south, east, north) in degrees
STUDY_BBOX: tuple[float, float, float, float] = (73.5, 27.5, 78.5, 32.5)

# Delhi reference point (India Gate): distances/bearings are measured from here
DELHI_LAT, DELHI_LON = 28.61, 77.21

# Radius for selecting Delhi air-quality stations
AQ_RADIUS_KM = 25

IST = timezone(timedelta(hours=5, minutes=30))

# validated categorical chart palette (dataviz), fixed order per entity, never cycled
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
INK = "#191919"
