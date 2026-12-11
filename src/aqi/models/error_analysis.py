"""Error analysis (PLAN 4.10): the 10 worst h = 1 days per LOSO season, tagged with likely causes.

uv run python -m aqi.models.error_analysis

Model: frozen met-free LightGBM (full-year training, ADR-007). Tags are rules on data we hold; the
target-day weather in them is reanalysis (hindsight), used only to explain errors.
"""

from __future__ import annotations

import logging
import re
import sys

import numpy as np
import pandas as pd
from sqlalchemy import text

from aqi.models import evaluate as ev
from aqi.models.baselines import Persistence
from aqi.models.tune import frozen_model, frozen_off_season

log = logging.getLogger("aqi.models")
H = 1
TOP = 10


def _dir(sin: pd.Series, cos: pd.Series) -> pd.Series:
    return np.degrees(np.arctan2(sin, cos)) % 360


def tags(d: pd.DataFrame, fire_p90: pd.Series) -> pd.Series:
    """d: test rows with y, yhat, persistence and features; one tag string per row."""
    out = []
    for _, r in d.iterrows():
        tg = []
        if r["diwali_t1"] == 1:
            tg.append("Diwali")
        if r["fut_h1_rain"] >= 2 or r["met_rain24"] >= 2:
            tg.append("rain")
        if r["n_stations"] < 15:
            tg.append(f"few stations ({int(r['n_stations'])})")
        dw = abs((r["wd_t1"] - r["wd_t0"] + 180) % 360 - 180)
        if dw > 90:
            tg.append(f"wind shift {r['wd_t0']:.0f}°→{r['wd_t1']:.0f}°")
        ratio = r["fut_h1_blh_min"] / r["met_blh_night_min"] if r["met_blh_night_min"] else np.nan
        if ratio > 2:
            tg.append("deeper mixing")
        elif ratio < 0.5:
            tg.append("shallower mixing")
        if pd.isna(r["pm_t0_partial"]):
            tg.append("no PM today (fallback)")
        jump = r["y"] / r["persistence"] - 1
        if abs(jump) > 0.5:
            tg.append(f"jump {jump:+.0%} vs today")
        if r["fire_tw24"] > fire_p90.get(r["season"], np.inf):
            tg.append("fire-load spike")
        out.append(", ".join(tg) or "–")
    return pd.Series(out, index=d.index)


def main() -> int:
    from aqi.config import PROJECT_ROOT
    from aqi.db import get_engine

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s",
                        stream=sys.stdout)  # fmt: skip
    with get_engine().connect() as conn:
        df = ev.load_dataset(conn)
        st = pd.read_sql(text("SELECT date_ist, n_stations FROM clean.delhi_daily"), conn)
    st = st.set_index(pd.to_datetime(st["date_ist"]))["n_stations"]
    off = frozen_off_season()
    p = ev.run_loso(lambda: frozen_model(H), df, H, off_season=off)
    d = p.join(df.drop(columns=[c for c in df.columns if c.startswith("y_h") or c == "season"]))
    d["persistence"] = Persistence().predict(d)
    d["err"] = d["yhat"] - d["y"]
    d["target_day"] = d.index + pd.Timedelta(days=H)
    d["n_stations"] = st.reindex(d["target_day"]).to_numpy()
    d["diwali_t1"] = df["cal_diwali_window"].shift(-1).reindex(d.index)
    d["wd_t0"] = _dir(d["met_wd10_sin"], d["met_wd10_cos"])
    d["wd_t1"] = _dir(d["fut_h1_wd10_sin"], d["fut_h1_wd10_cos"])
    fire_p90 = d.groupby("season")["fire_tw24"].quantile(0.9)
    d["tags"] = tags(d, fire_p90)

    worst = (d.assign(abs_err=d["err"].abs()).sort_values("abs_err", ascending=False)
             .groupby("season").head(TOP).sort_values(["season", "abs_err"],
                                                      ascending=[True, False]))  # fmt: skip

    # tag frequency among worst days vs all test days
    def share(x: pd.DataFrame) -> pd.Series:
        keys = ["Diwali", "rain", "few stations", "wind shift", "deeper mixing",
                "shallower mixing", "no PM today", "jump", "fire-load spike"]  # fmt: skip
        return pd.Series({k: 100 * x["tags"].str.contains(re.escape(k)).mean() for k in keys})

    freq = pd.DataFrame({"worst_%": share(worst), "all_test_days_%": share(d)})
    freq["ratio"] = freq["worst_%"] / freq["all_test_days_%"].replace(0, np.nan)
    sign = {"under": int((worst["err"] < 0).sum()), "over": int((worst["err"] > 0).sum())}
    pers_err = (worst["persistence"] - worst["y"]).abs()
    beat = int((pers_err < worst["abs_err"]).sum())
    log.info("\n%s\n%s", freq.round(1), sign)
    write_report(PROJECT_ROOT / "reports" / "error_analysis.md", worst, freq, sign, beat, len(d))
    get_engine().dispose()
    return 0


def _kept_takeaways(path) -> str:
    if path.exists():
        m = re.search(r"## Takeaways\n\n(.*?)\n\n## Worst days", path.read_text(encoding="utf-8"),
                      re.DOTALL)  # fmt: skip
        if m:
            return m.group(1)
    return "(to be written after reading the results)"


def write_report(path, worst, freq, sign, beat: int, n: int) -> None:
    lines = [
        "# Error analysis (PLAN 4.10)",
        "",
        f"The {TOP} largest absolute errors per LOSO test season (2018–2021) of the frozen",
        f"met-free LightGBM at h = {H} ({len(worst)} of {n} test days). Units µg/m³; error =",
        "forecast − observed. Tags are rules on our data; the target-day weather in them is ERA5",
        "reanalysis (hindsight), used only to explain errors, never as a model input here.",
        "",
        "Tag rules: **Diwali** target day in D−1…D+2; **rain** ≥ 2 mm on T or T+1; **few",
        "stations** < 15 valid sites on the target day; **wind shift** 10 m wind direction",
        "changes > 90° from T to T+1; **deeper/shallower mixing** night-time minimum BLH of",
        "T+1 vs T ratio > 2 / < 0.5; **no PM today** persistence fell back to earlier days;",
        "**jump** observed differs from today's level by > 50%; **fire-load spike**",
        "transport-weighted fire load above the season's 90th percentile.",
        "",
        "## Tag frequency",
        "",
        ev.md_table(freq.reset_index(names="tag")),
        "",
        f"Sign of the worst errors: {sign['under']} under-forecasts, "
        f"{sign['over']} over-forecasts.",
        f"Persistence was closer than the model on {beat} of these {len(worst)} days.",
        "",
        "## Takeaways",
        "",
        _kept_takeaways(path),
        "",
        "## Worst days",
        "",
    ]
    cols = ["target_day", "y", "yhat", "err", "persistence", "fire_tw24", "tags"]
    for s, g in worst.groupby("season"):
        t = g[cols].copy()
        t["target_day"] = t["target_day"].dt.date.astype(str)
        lines += [f"### {s}", "", ev.md_table(t, "{:.0f}"), ""]
    path.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
