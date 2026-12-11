"""Vectorised geodesy helpers (spherical Earth). Angles in degrees, distances in km."""

from __future__ import annotations

import numpy as np

EARTH_R_KM = 6371.0


def haversine_km(lat1, lon1, lat2, lon2):
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dp, dl = p2 - p1, np.radians(np.asarray(lon2) - np.asarray(lon1))
    a = np.sin(dp / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return 2 * EARTH_R_KM * np.arcsin(np.sqrt(a))


def initial_bearing_deg(lat1, lon1, lat2, lon2):
    """Bearing from point 1 towards point 2, clockwise from north, in [0, 360)."""
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dl = np.radians(np.asarray(lon2) - np.asarray(lon1))
    x = np.sin(dl) * np.cos(p2)
    y = np.cos(p1) * np.sin(p2) - np.sin(p1) * np.cos(p2) * np.cos(dl)
    return (np.degrees(np.arctan2(x, y)) + 360) % 360


def angular_diff_deg(a, b):
    """Smallest absolute difference between two directions, in [0, 180]."""
    d = np.abs((np.asarray(a) - np.asarray(b)) % 360)
    return np.minimum(d, 360 - d)


def wind_from_deg(u, v):
    """Meteorological direction the wind blows FROM (0 = north, 90 = east), in [0, 360)."""
    return (np.degrees(np.arctan2(-np.asarray(u), -np.asarray(v))) + 360) % 360
