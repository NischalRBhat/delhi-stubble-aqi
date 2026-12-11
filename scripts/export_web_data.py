"""Convert the derived-data snapshot into compact files for the static web app (ADR-013).

uv run python scripts/export_web_data.py [--snapshot sample_data/snapshot] [--out web/src/data]

Reads only sample_data/snapshot (derived outputs) and the public reports; needs no database
and no keys. Output goes to web/src/data/ (gitignored), which Observable Framework bundles.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SNAP = ROOT / "sample_data" / "snapshot"
OUT = ROOT / "web" / "src" / "data"
REPORT = ROOT / "reports" / "attribution.md"
SEASONS = (2018, 2019, 2020, 2021, 2025, 2026)


def season_of(d: pd.Series) -> pd.Series:
    """Season = calendar year for days between 15 Sep and 15 Dec, else missing."""
    d = pd.to_datetime(d)
    ok = ((d.dt.month == 9) & (d.dt.day >= 15)) | d.dt.month.isin([10, 11])
    ok |= (d.dt.month == 12) & (d.dt.day <= 15)
    return d.dt.year.where(ok)


def _num(cell: str) -> dict:
    """'19 (17–25)' -> {'v': 19, 'lo': 17, 'hi': 25}."""
    m = re.match(r"\s*([\d.]+)\s*\(([\d.]+)[–-]([\d.]+)\)", cell)
    if m:
        return {"v": float(m[1]), "lo": float(m[2]), "hi": float(m[3])}
    return {"v": float(cell), "lo": None, "hi": None}


def parse_season_shares(md: str) -> dict:
    """The '5.3–5.4 Stubble share by season' tables of reports/attribution.md."""
    out, variant, lines = {}, None, md.splitlines()
    start = next(i for i, ln in enumerate(lines) if ln.startswith("## 5.3"))
    for ln in lines[start + 1 :]:
        if ln.startswith("## "):
            break
        if ln.startswith("### "):
            variant = ln[4:].strip()
            out[variant] = []
            continue
        if variant and ln.startswith("| 20"):
            c = [x.strip() for x in ln.strip("|").split("|")]
            out[variant].append(
                {
                    "season": int(c[0]),
                    "days": int(c[1]),
                    "pm25_mean": float(c[2]),
                    "share": _num(c[3]),
                    "peak": _num(c[4]),
                    "worst10": _num(c[5]),
                    "ugm3_season": _num(c[6]),
                    "ugm3_peak": _num(c[7]),
                }
            )
    return out


def write_csv(df: pd.DataFrame, name: str, out: Path, digits: int = 2) -> None:
    df = df.copy()
    for c in df.select_dtypes("bool").columns:  # 1/0: d3.autoType reads only lowercase true/false
        df[c] = df[c].astype(int)
    for c in df.select_dtypes("number").columns:
        if c not in ("season", "horizon", "n", "reduction_pct", "days", "n_sites"):
            df[c] = df[c].round(digits)
    df.to_csv(out / name, index=False, lineterminator="\n")


def export(snap: Path = SNAP, out: Path = OUT) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    rd = lambda n: pd.read_parquet(snap / f"{n}.parquet")  # noqa: E731

    obs = rd("observed")
    obs["season"] = season_of(obs["date"])
    write_csv(obs, "observed.csv", out, 1)

    att = rd("attribution")
    write_csv(att, "attribution.csv", out, 3)

    grid = rd("fire_grid")
    grid["season"] = season_of(grid["date"])
    grid = grid.groupby(["season", "date", "lat", "lon"], as_index=False)[["n", "frp_sum"]].sum()
    for s, g in grid.groupby("season"):
        write_csv(g.drop(columns="season").rename(columns={"frp_sum": "frp"}),
                  f"fire_grid_{int(s)}.csv", out, 2)  # fmt: skip

    pw = rd("path_wind")
    pw["season"] = season_of(pw["date"])
    write_csv(pw.dropna(subset=["season"]), "path_wind.csv", out, 2)

    for name in ("weather_daily", "fires_state_daily", "drivers_daily", "shap_daily",
                 "whatif", "forecast_eval", "forecast_log", "predictions", "events"):  # fmt: skip
        df = rd(name)
        if name == "predictions":
            df = df.drop(columns="run_id")
        write_csv(df, f"{name}.csv", out, 3)

    shutil.copy(snap / "regions.geojson", out / "regions.geojson")
    for name in ("checks.json", "grid_points.json", "monitoring.json"):
        shutil.copy(snap / name, out / name)

    meta = json.loads((snap / "meta.json").read_text(encoding="utf-8"))
    meta["season_shares"] = parse_season_shares(REPORT.read_text(encoding="utf-8"))
    meta["seasons"] = list(SEASONS)
    (out / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")

    size = sum(p.stat().st_size for p in out.iterdir())
    files = sorted(p.name for p in out.iterdir())
    print(f"web data -> {out}: {len(files)} files, {size / 1e6:.1f} MB")
    return {"files": files, "mb": round(size / 1e6, 2)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--snapshot", type=Path, default=SNAP)
    ap.add_argument("--out", type=Path, default=OUT)
    a = ap.parse_args(argv)
    export(a.snapshot, a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
