"""Static backend (ADR-011): answers the dashboard's API calls from a snapshot directory.

AQI_DATA_DIR=sample_data/snapshot uv run streamlit run app/dashboard.py

Same paths, parameters and JSON shapes as `aqi.api.main` (checked by tests/test_static.py),
built from the files `aqi.snapshot` writes. Needs only pandas, pyarrow and pydantic: no
database, API keys or model files. Unknown dates give the same empty answers as the API
(404 -> {} in the dashboard client).
"""

from __future__ import annotations

import json
import math
from datetime import date
from functools import cached_property
from pathlib import Path

import pandas as pd

from aqi import naqi
from aqi.api import schemas as s
from aqi.api.texts import ATTRIBUTION_NOTES, DISCLAIMER, WHATIF_NOTE

CONFIDENCE = {"l": ["l", "n", "h"], "n": ["n", "h"], "h": ["h"]}
MAX_CELLS = 5000


class NotFound(LookupError):
    pass


def _d(v) -> date:
    return v if isinstance(v, date) else date.fromisoformat(str(v))


def _none(v):
    return None if v is None or (isinstance(v, float) and math.isnan(v)) else v


def _cat(pm25) -> dict | None:
    c = naqi.category(_none(pm25))
    return {"name": c.name, "colour": c.colour, "text": c.text} if c else None


class StaticBackend:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        if not (self.root / "meta.json").exists():
            raise FileNotFoundError(f"no snapshot in {self.root} (run `python -m aqi.snapshot`)")

    def _pq(self, name: str) -> pd.DataFrame:
        df = pd.read_parquet(self.root / f"{name}.parquet")
        for c in ("date", "issue_date", "target_date"):
            if c in df:
                df[c] = pd.to_datetime(df[c]).dt.date
        return df

    def _json(self, name: str):
        return json.loads((self.root / name).read_text(encoding="utf-8"))

    @cached_property
    def meta(self) -> dict:
        return self._json("meta.json")

    @cached_property
    def predictions(self) -> pd.DataFrame:
        return self._pq("predictions")

    @cached_property
    def observed_df(self) -> pd.DataFrame:
        return self._pq("observed")

    @cached_property
    def attribution_df(self) -> pd.DataFrame:
        return self._pq("attribution")

    @cached_property
    def fire_df(self) -> pd.DataFrame:
        return self._pq("fire_grid")

    @cached_property
    def wind_df(self) -> pd.DataFrame:
        return self._pq("path_wind").set_index("date")

    @cached_property
    def whatif_df(self) -> pd.DataFrame:
        return self._pq("whatif").set_index(["date", "reduction_pct"])

    # ------------------------------------------------------------ dispatch

    def get(self, path: str, **params) -> dict | list:
        """Like GET {path}?{params}; raises NotFound where the API answers 404."""
        routes = {
            "/health": self.health,
            "/forecast": self.forecast,
            "/forecast/series": self.forecast_series,
            "/attribution": self.attribution,
            "/observed": self.observed,
            "/fires": self.fires,
            "/regions": self.regions,
            "/whatif": self.whatif,
            "/monitoring": self.monitoring,
        }
        if path not in routes:
            raise NotFound(path)
        return routes[path](**{k: v for k, v in params.items() if v is not None})

    # ------------------------------------------------------------ endpoints

    def health(self) -> dict:
        p, a = self.predictions, self.attribution_df
        return s.Health(
            status="ok (static snapshot)",
            database=False,
            active_models=[s.ActiveModel(**m) for m in self.meta["active_models"]],
            latest_issue_date=p["issue_date"].max() if len(p) else None,
            latest_features_date=self.wind_df.index.max() if len(self.wind_df) else None,
            latest_attribution_date=a["date"].max() if len(a) else None,
            disclaimer=DISCLAIMER,
        ).model_dump(mode="json")

    def forecast(self, issue_date=None) -> dict:
        p = self.predictions
        d = _d(issue_date) if issue_date else p["issue_date"].max()
        rows = p[p["issue_date"] == d].sort_values("horizon")
        if rows.empty:
            raise NotFound("no forecast for this issue date")
        items = [
            s.ForecastItem(
                horizon=int(r.horizon),
                target_date=r.target_date,
                p10=r.p10,
                p50=r.p50,
                p90=r.p90,
                p_severe=_none(r.p_severe),
                alert=bool(r.alert),
                category=_cat(r.p50),
            )
            for r in rows.itertuples()
        ]
        return s.Forecast(issue_date=d, run_id=rows["run_id"].iloc[0], items=items).model_dump(
            mode="json"
        )

    def forecast_series(self, start, end, horizon=1) -> list:
        a, b, h = _d(start), _d(end), int(horizon)
        p = self.predictions
        p = p[(p["horizon"] == h) & (p["target_date"] >= a) & (p["target_date"] <= b)]
        obs = self.observed_df.set_index("date")["pm25"]
        out = [
            s.ForecastPoint(
                issue_date=r.issue_date,
                target_date=r.target_date,
                p10=r.p10,
                p50=r.p50,
                p90=r.p90,
                alert=bool(r.alert),
                observed=_none(obs.get(r.target_date)),
            )
            for r in p.sort_values("target_date").itertuples()
        ]
        return [x.model_dump(mode="json") for x in out]

    def attribution(self, start, end, variant="pm_lags") -> dict:
        a, b = _d(start), _d(end)
        df = self.attribution_df
        df = df[(df["variant"] == variant) & (df["date"] >= a) & (df["date"] <= b)]
        days = [
            s.AttributionDay(**{k: _none(v) for k, v in r.items() if k != "variant"})
            for r in df.sort_values("date").to_dict("records")
        ]
        return s.Attribution(
            variant=variant,
            validated=variant == "pm_lags",
            note=ATTRIBUTION_NOTES[variant],
            days=days,
        ).model_dump(mode="json")

    def observed(self, start, end) -> list:
        a, b = _d(start), _d(end)
        df = self.observed_df
        df = df[(df["date"] >= a) & (df["date"] <= b)]
        return [
            s.ObservedDay(
                date=r.date,
                pm25=r.pm25,
                p25=_none(r.p25),
                p75=_none(r.p75),
                n_sites=int(r.n_sites),
                category=_cat(r.pm25),
            ).model_dump(mode="json")
            for r in df.itertuples()
        ]

    def fires(self, date, min_confidence="n", cell=0.1) -> dict:
        d = _d(date)
        if abs(float(cell) - 0.1) > 1e-9:
            raise NotFound("the static snapshot holds the 0.1° grid only")
        f = self.fire_df
        f = f[(f["date"] == d) & f["conf"].isin(CONFIDENCE[min_confidence])]
        g = (
            f.groupby(["lat", "lon"], as_index=False)[["n", "frp_sum"]]
            .sum()
            .sort_values("n", ascending=False)
            .head(MAX_CELLS)
        )
        wind = None
        if d in self.wind_df.index:
            u, v = (float(x) for x in self.wind_df.loc[d, ["u100", "v100"]])
            wind = {
                "u100": u,
                "v100": v,
                "speed": math.hypot(u, v),
                "from_deg": (math.degrees(math.atan2(-u, -v)) + 360) % 360,
            }
        feats = [
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [float(r.lon), float(r.lat)]},
                "properties": {"n": int(r.n), "frp_sum": round(float(r.frp_sum), 1)},
            }
            for r in g.itertuples()
        ]
        return {
            "type": "FeatureCollection",
            "features": feats,
            "properties": {
                "date": d.isoformat(),
                "cell_deg": 0.1,
                "min_confidence": min_confidence,
                "n_cells": len(feats),
                "n_detections": int(g["n"].sum()),
                "path_wind": wind,
                "truncated": len(feats) == MAX_CELLS,
                "source": "Derived from NASA FIRMS VIIRS NOAA-20",
            },
        }

    def regions(self) -> dict:
        return self._json("regions.geojson")

    def whatif(self, date, reduction_pct=50.0) -> dict:
        d, pct = _d(date), float(reduction_pct)
        key = (d, int(round(pct / 10) * 10))
        if key not in self.whatif_df.index:
            raise NotFound("no features for this date (the snapshot covers in-season days)")
        r = self.whatif_df.loc[key]
        return s.WhatIf(
            date=d,
            reduction_pct=key[1],
            pm25_pred=float(r.pm25_pred),
            pm25_scenario=_none(float(r.pm25_scenario)),
            pm25_nofire=_none(float(r.pm25_nofire)),
            note=WHATIF_NOTE,
        ).model_dump(mode="json")

    def monitoring(self) -> dict:
        m = self._json("monitoring.json")
        m["snapshot"] = True
        return m
