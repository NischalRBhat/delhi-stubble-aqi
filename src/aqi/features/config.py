"""Feature parameters (PLAN §9). Change here, not in the feature code."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FeatureConfig:
    # issue time and data-availability windows (local IST hours)
    issue_hour: int = 18  # forecasts are issued at 18:00 IST on day T
    fire_cutoff_hour: int = 15  # FIRMS NRT latency ~3 h: fires acquired by 15:00 IST are usable
    # ground PM2.5
    partial_min_hours: int = 9  # of the 18 hours 00:00-17:59 IST on T
    eve_min_hours: int = 4  # of the 6 hours 12:00-17:59 IST on T
    min_sites: int = 10  # same city-day rule as clean.delhi_daily (PLAN §5)
    # fires (ADR-006)
    fire_family: str = "VIIRS_NOAA20"
    outage_check_family: str = "VIIRS_SNPP"
    outage_other_min: int = 50  # 0 primary detections while the other family sees >= 50 -> outage
    fire_confidence: tuple[str, ...] = ("n", "h")
    source_states: tuple[str, ...] = ("Punjab", "Haryana")
    rings_km: tuple[float, ...] = (150.0, 300.0, 500.0)
    # transport-aware load (PLAN §9)
    cone_deg: float = 30.0
    taus_h: tuple[int, ...] = (12, 24, 48)
    min_ws_ms: float = 0.5  # floor for the travel-speed denominator
    # weather
    receptor_grid: str = "delhi"
    path_grids: tuple[str, ...] = ("panipat", "karnal", "ambala")
    calm_ms: float = 1.0
    horizons: tuple[int, ...] = (1, 2, 3)


CFG = FeatureConfig()
