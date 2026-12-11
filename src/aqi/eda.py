"""EDA figures for PLAN 2.5. Run all: `uv run python scripts/eda.py`.

Holdout discipline (PLAN §10): target (PM2.5) data is shown only for 2018-2022; 2025 is the
locked holdout and 2026 the extra test. Fire/weather inputs and station *counts* may cover all
years.
Colors: validated categorical order (dataviz palette), fixed per entity, never cycled.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402
from sqlalchemy import text  # noqa: E402

from aqi.config import PROJECT_ROOT  # noqa: E402
from aqi.constants import SERIES  # noqa: E402
from aqi.db import get_engine  # noqa: E402

FIG_DIR = PROJECT_ROOT / "reports" / "figures"
TRAIN_YEARS = [2018, 2019, 2020, 2021, 2022]
TARGET_MAX_DATE = "2024-12-31"  # never read target rows after this in EDA
YEAR_COLOR = dict(zip(TRAIN_YEARS, SERIES, strict=False))
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
BLUES = LinearSegmentedColormap.from_list(
    "blues", ["#84b9f3", "#519ced", "#257de0", "#1b64be", "#0f4a96", "#0e3d7e"]
)
SEVERE = 250
FAMILY = "VIIRS_NOAA20"  # most complete fire family (ADR-006)
SOURCE_STATES = ("Punjab", "Haryana")

plt.rcParams.update(
    {
        "figure.dpi": 110,
        "savefig.dpi": 150,
        "font.size": 10,
        "axes.edgecolor": INK2,
        "axes.labelcolor": INK,
        "axes.titlesize": 12,
        "axes.titleweight": "bold",
        "axes.titlelocation": "left",
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.color": GRID,
        "grid.linewidth": 0.8,
        "xtick.color": INK2,
        "ytick.color": INK2,
        "lines.linewidth": 2,
        "legend.frameon": False,
        "figure.facecolor": "white",
        "axes.facecolor": "white",
    }
)


# -- data ------------------------------------------------------------------------
def _q(sql: str, **params) -> pd.DataFrame:
    with get_engine().connect() as c:
        return pd.read_sql(text(sql), c, params=params)


def season_mask(d: pd.Series) -> pd.Series:
    md = d.dt.month * 100 + d.dt.day
    return (md >= 915) & (md <= 1215)


def day_of_season(d: pd.Series) -> pd.Series:
    start = pd.to_datetime(d.dt.year.astype(str) + "-09-15")
    return (d - start).dt.days


def load_target() -> pd.DataFrame:
    df = _q(
        "SELECT date_ist, pm25, n_stations FROM clean.delhi_daily "
        "WHERE is_valid AND date_ist <= :mx",
        mx=TARGET_MAX_DATE,
    )
    df["date_ist"] = pd.to_datetime(df["date_ist"])
    return df


def load_fire_daily() -> pd.DataFrame:
    """NOAA-20 daily detections and FRP: source states vs others."""
    df = _q(
        "SELECT date_ist, state, sum(n) n, sum(frp_sum) frp FROM clean.fire_daily "
        "WHERE family = :f GROUP BY 1, 2",
        f=FAMILY,
    )
    df["date_ist"] = pd.to_datetime(df["date_ist"])
    return df


def source_frp(fire: pd.DataFrame) -> pd.Series:
    s = fire[fire["state"].isin(SOURCE_STATES)].groupby("date_ist")["frp"].sum()
    idx = pd.date_range("2018-04-01", fire["date_ist"].max(), freq="D")
    return s.reindex(idx, fill_value=0.0)


def load_weather(grid: str = "delhi") -> pd.DataFrame:
    df = _q("SELECT * FROM clean.weather_daily WHERE grid_id = :g", g=grid)
    df["date_ist"] = pd.to_datetime(df["date_ist"])
    return df


def diwali_dates() -> pd.Series:
    df = _q("SELECT event_date FROM ref.events WHERE event_type = 'diwali' ORDER BY 1")
    return pd.to_datetime(df["event_date"])


def _save(fig, name: str) -> Path:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    p = FIG_DIR / name
    fig.savefig(p, bbox_inches="tight")
    plt.close(fig)
    return p


def _label_end(ax, x, y, label, color):
    ax.annotate(
        label, (x, y), xytext=(4, 0), textcoords="offset points", va="center",
        fontsize=9, color=INK, fontweight="bold",
    )  # fmt: skip
    ax.plot([x], [y], "o", ms=5, color=color, mec="white", mew=1.5)


# -- figures ---------------------------------------------------------------------
def fig_seasonal_profile(t: pd.DataFrame) -> dict:
    s = t[season_mask(t.date_ist) & t.date_ist.dt.year.isin(TRAIN_YEARS)].copy()
    s["dos"] = day_of_season(s.date_ist)
    fig, ax = plt.subplots(figsize=(9, 4.6))
    for y in TRAIN_YEARS:
        g = s[s.date_ist.dt.year == y].set_index("dos")["pm25"].reindex(range(92))
        ax.plot(g.index, g.values, color=YEAR_COLOR[y], label=str(y))
        last = g.dropna()
        if len(last):
            _label_end(ax, last.index[-1], last.to_numpy()[-1], str(y), YEAR_COLOR[y])
    ax.axhline(SEVERE, color=INK2, lw=1, ls="--")
    ax.text(1, SEVERE + 6, "Severe (> 250)", color=INK2, fontsize=9)
    ticks = [0, 16, 30, 47, 61, 77, 91]
    ax.set_xticks(ticks, ["Sep 15", "Oct 1", "Oct 15", "Nov 1", "Nov 15", "Dec 1", "Dec 15"])
    ax.set_ylabel("Delhi daily PM2.5 (µg/m³)")
    ax.set_title("Delhi PM2.5 climbs from mid-October and peaks in early November")
    ax.legend(ncol=5, loc="upper left", fontsize=9)
    ax.set_ylim(0, None)
    _save(fig, "01_seasonal_profile.png")
    s["period"] = np.select(
        [s.dos < 30, s.dos.between(30, 66), s.dos > 66], ["early", "peak", "late"], default="?"
    )
    by = s.groupby("period")["pm25"].median().round().to_dict()
    sev = s.assign(sev=s.pm25 > SEVERE).groupby(s.date_ist.dt.year)["sev"].sum().to_dict()
    return {"median_by_period": by, "severe_days_by_season": sev}


def fig_fire_by_state(fire: pd.DataFrame) -> dict:
    f = fire[season_mask(fire.date_ist)].copy()
    f["season"] = f.date_ist.dt.year
    f["grp"] = np.where(f.state.isin(SOURCE_STATES), f.state, "Other")
    tab = f.pivot_table(index="season", columns="grp", values="n", aggfunc="sum").fillna(0)
    tab = tab[["Punjab", "Haryana", "Other"]]
    fig, ax = plt.subplots(figsize=(9, 4.4))
    bottom = np.zeros(len(tab))
    for col, color in zip(tab.columns, SERIES[:3], strict=True):
        ax.bar(tab.index, tab[col], bottom=bottom, color=color, label=col, width=0.62,
               edgecolor="white", linewidth=2)  # fmt: skip
        bottom += tab[col].to_numpy()
    for x, tot in zip(tab.index, bottom, strict=True):
        ax.text(x, tot, f"{tot / 1000:.0f}k", ha="center", va="bottom", fontsize=9, color=INK)
    ax.set_xticks(tab.index)
    ax.set_ylabel("Fire detections, Sep 15 – Dec 15 (NOAA-20 VIIRS)")
    ax.set_title("Detected fires fell sharply after 2021, mostly in Punjab")
    ax.legend(loc="upper right")
    ax.grid(axis="x", visible=False)
    _save(fig, "02_fires_by_state.png")
    share = (100 * tab["Punjab"] / tab.sum(axis=1)).round(1)
    return {
        "season_totals": tab.sum(axis=1).astype(int).to_dict(),
        "punjab_share_pct": share.to_dict(),
    }


def _oct_nov_frame(t: pd.DataFrame, frp: pd.Series, lag_max: int = 5) -> pd.DataFrame:
    d = t[t.date_ist.dt.month.isin([10, 11]) & t.date_ist.dt.year.isin(TRAIN_YEARS)].copy()
    d = d.set_index("date_ist")
    d["y"] = np.log(d["pm25"])
    d["doy"] = d.index.dayofyear
    for k in range(lag_max + 1):
        d[f"x{k}"] = np.log1p(frp.reindex(d.index - pd.Timedelta(days=k)).to_numpy())
    return d


def fig_lag_correlation(t: pd.DataFrame, frp: pd.Series) -> dict:
    d = _oct_nov_frame(t, frp)
    lags = list(range(6))
    raw = [d["y"].corr(d[f"x{k}"], method="spearman") for k in lags]
    # anomalies: remove the shared seasonal cycle (mean by day of year across seasons)
    an = d.copy()
    cols = ["y"] + [f"x{k}" for k in lags]
    an[cols] = an[cols] - an.groupby("doy")[cols].transform("mean")
    anom = [an["y"].corr(an[f"x{k}"], method="spearman") for k in lags]
    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    ax.plot(lags, raw, marker="o", ms=8, color=SERIES[0], label="Raw daily values")
    ax.plot(lags, anom, marker="o", ms=8, color=SERIES[1], label="Seasonal cycle removed")
    for series in (raw, anom):
        k = int(np.nanargmax(series))
        ax.annotate(f"{series[k]:.2f}", (k, series[k]), xytext=(0, 8),
                    textcoords="offset points", ha="center", fontsize=9, color=INK)  # fmt: skip
    ax.axhline(0, color=INK2, lw=1)
    ax.set_xticks(lags, [f"{k} d" for k in lags])
    ax.set_xlabel("Lag: fire FRP on day t − k vs Delhi PM2.5 on day t")
    ax.set_ylabel("Spearman correlation")
    ax.set_title("Punjab + Haryana fire power vs Delhi PM2.5 (Oct–Nov 2018–2022)")
    ax.legend(loc="lower left")
    _save(fig, "03_fire_pm_lag_correlation.png")
    return {"n_days": int(len(d)), "raw": np.round(raw, 2).tolist(),
            "anomaly": np.round(anom, 2).tolist()}  # fmt: skip


def wind_from_deg(u: pd.Series, v: pd.Series) -> pd.Series:
    """Meteorological 'wind from' direction in degrees (0 = from north, 90 = from east)."""
    return (np.degrees(np.arctan2(-u, -v)) + 360) % 360


def fig_wind_rose(t: pd.DataFrame, w: pd.DataFrame) -> dict:
    d = t.merge(w[["date_ist", "u10_mean", "v10_mean", "ws10_mean"]], on="date_ist")
    d = d[d.date_ist.dt.year.isin(TRAIN_YEARS)]
    d["wd"] = wind_from_deg(d.u10_mean, d.v10_mean)
    groups = {
        "Severe days (PM2.5 > 250)": d[d.pm25 > SEVERE],
        "Moderate days (61–90)": d[d.pm25.between(61, 90)],
    }
    edges = np.arange(-11.25, 360, 22.5)
    fig, axes = plt.subplots(1, 2, figsize=(9.5, 4.8), subplot_kw={"projection": "polar"})
    out = {}
    for ax, (name, g) in zip(axes, groups.items(), strict=True):
        wd = (g.wd + 11.25) % 360 - 11.25
        counts, _ = np.histogram(wd, bins=edges)
        pct = 100 * counts / max(len(g), 1)
        theta = np.radians(np.arange(0, 360, 22.5))
        ax.bar(theta, pct, width=np.radians(20), color=SERIES[0], edgecolor="white", lw=1)
        ax.set_theta_zero_location("N")
        ax.set_theta_direction(-1)
        ax.set_xticks(np.radians([0, 90, 180, 270]), ["N", "E", "S", "W"])
        ax.set_title(f"{name}\nn = {len(g)}, mean wind {g.ws10_mean.mean():.1f} m/s", fontsize=10)
        ax.tick_params(colors=INK2, labelsize=8)
        nw = ((g.wd >= 270) & (g.wd < 360)).mean() * 100
        out[name] = {"n": int(len(g)), "pct_from_NW_quadrant": round(nw, 1),
                     "mean_ws10": round(float(g.ws10_mean.mean()), 2)}  # fmt: skip
    rmax = max(ax.get_ylim()[1] for ax in axes)
    for ax in axes:
        ax.set_ylim(0, rmax)  # same radial scale so the panels compare
    fig.suptitle("Wind direction at Delhi (10 m, daily mean): % of days per sector",
                 x=0.02, y=1.06, ha="left", fontweight="bold")  # fmt: skip
    _save(fig, "04_wind_rose_severe_vs_moderate.png")
    return out


def fig_pm_vs_blh(t: pd.DataFrame, w: pd.DataFrame, frp: pd.Series) -> dict:
    d = t.merge(w[["date_ist", "blh_night_min"]], on="date_ist")
    d = d[season_mask(d.date_ist) & d.date_ist.dt.year.isin(TRAIN_YEARS)].dropna()
    d["frp"] = np.log1p(frp.reindex(d.date_ist).to_numpy())
    fig, ax = plt.subplots(figsize=(8, 4.8))
    sc = ax.scatter(d.blh_night_min, d.pm25, c=d.frp, cmap=BLUES, s=40,
                    edgecolor="white", linewidth=0.8)  # fmt: skip
    cb = fig.colorbar(sc, ax=ax, pad=0.01)
    cb.set_label("log(1 + Punjab+Haryana FRP, same day)", color=INK2)
    cb.outline.set_visible(False)
    ax.set_xscale("log")
    ax.set_xlabel("Night-time minimum boundary-layer height at Delhi (m, log scale)")
    ax.set_ylabel("Delhi daily PM2.5 (µg/m³)")
    ax.set_title("Shallow night-time mixing layers go with high PM2.5 (seasons 2018–2022)")
    _save(fig, "05_pm_vs_night_blh.png")
    rho = d.pm25.corr(d.blh_night_min, method="spearman")
    low = d[d.blh_night_min < d.blh_night_min.quantile(0.25)].pm25.median()
    high = d[d.blh_night_min > d.blh_night_min.quantile(0.75)].pm25.median()
    return {
        "n": int(len(d)),
        "spearman": round(rho, 2),
        "median_pm_lowest_blh_quartile": round(low),
        "median_pm_highest_blh_quartile": round(high),
    }


def fig_diwali(t: pd.DataFrame, frp: pd.Series) -> dict:
    s = t.set_index("date_ist")["pm25"]
    fig, ax = plt.subplots(figsize=(8.5, 4.6))
    out = {}
    rel = range(-7, 8)
    for dd in diwali_dates():
        if dd.year not in TRAIN_YEARS:
            continue
        idx = [dd + pd.Timedelta(days=k) for k in rel]
        y = s.reindex(idx).to_numpy()
        if np.isnan(y).all():
            out[dd.year] = "no valid PM2.5 around Diwali"
            continue
        fire = float(frp.reindex(idx).sum())
        ax.plot(list(rel), y, color=YEAR_COLOR[dd.year], marker="o", ms=4, label=str(dd.year))
        k = int(np.flatnonzero(~np.isnan(y))[-1])  # label at the last valid day
        _label_end(ax, list(rel)[k], y[k], str(dd.year), YEAR_COLOR[dd.year])
        before, after = np.nanmean(y[4:7]), np.nanmean(y[8:11])  # D-3..D-1 vs D+1..D+3
        out[dd.year] = {
            "diwali": str(dd.date()),
            "pm_before": round(before),
            "pm_after": round(after),
            "fire_frp_window_GW": round(fire / 1000, 1),
        }
    ax.axvline(0, color=INK2, lw=1, ls="--")
    ax.text(0.15, ax.get_ylim()[0] + 8, "Diwali", color=INK2, fontsize=9, va="bottom")
    ax.set_xlabel("Days relative to Diwali")
    ax.set_ylabel("Delhi daily PM2.5 (µg/m³)")
    ax.set_title("PM2.5 around Diwali: a post-Diwali jump in 3 of 4 seasons")
    ax.legend(ncol=4, loc="upper center", bbox_to_anchor=(0.5, -0.14), fontsize=9)
    _save(fig, "06_diwali_effect.png")
    return out


def fig_coverage() -> dict:
    df = _q("SELECT date_ist, n_stations FROM clean.delhi_daily")  # counts only, no PM values
    df["date_ist"] = pd.to_datetime(df["date_ist"])
    idx = pd.date_range("2018-01-01", "2026-11-30", freq="D")
    s = df.set_index("date_ist")["n_stations"].reindex(idx, fill_value=0)
    years = sorted(set(idx.year))
    grid = np.full((len(years), 366), np.nan)
    for d, v in s.items():
        grid[years.index(d.year), d.dayofyear - 1] = v
    fig, ax = plt.subplots(figsize=(10, 3.8))
    cmap = BLUES.copy()
    cmap.set_bad("#f4f4f4")
    im = ax.imshow(np.where(grid == 0, np.nan, grid), aspect="auto", cmap=cmap,
                   interpolation="nearest")  # fmt: skip
    ax.set_yticks(range(len(years)), [str(y) for y in years])
    months = pd.date_range("2021-01-01", periods=12, freq="MS")
    ax.set_xticks(months.dayofyear - 1, months.strftime("%b"))
    ax.grid(False)
    for x in (257, 348):  # Sep 15, Dec 15
        ax.axvline(x, color=INK, lw=1, ls=":")
    cb = fig.colorbar(im, ax=ax, pad=0.01)
    cb.set_label("valid sites per day", color=INK2)
    cb.outline.set_visible(False)
    ax.set_title(
        "Ground-station coverage: valid PM2.5 sites per day (grey = none; dotted = season)"
    )
    _save(fig, "07_station_coverage.png")
    return {"days_ge10_sites_by_year": (s >= 10).groupby(s.index.year).sum().to_dict()}


def missing_hour_profile() -> dict:
    """ADR-005 check: share of QC-passed hours by IST hour of day, 2020 vs 2021."""
    df = _q(
        "SELECT extract(year FROM h.ts_utc AT TIME ZONE 'Asia/Kolkata')::int yr, "
        "extract(hour FROM h.ts_utc AT TIME ZONE 'Asia/Kolkata')::int hr, count(*) n "
        "FROM clean.aq_hourly h WHERE h.qc_flags = 0 AND h.ts_utc >= '2020-01-01' "
        "AND h.ts_utc < '2022-01-01' GROUP BY 1, 2"
    )
    p = df.pivot_table(index="hr", columns="yr", values="n", aggfunc="sum")
    share = (100 * p / p.sum()).round(2)
    night = share.loc[[0, 1, 2, 3, 4, 5]].sum().round(1).to_dict()
    return {"pct_of_hours_00_05_IST": night, "uniform_expectation": 25.0}


def run_all() -> dict:
    t = load_target()
    fire = load_fire_daily()
    frp = source_frp(fire)
    w = load_weather("delhi")
    return {
        "01_seasonal_profile": fig_seasonal_profile(t),
        "02_fires_by_state": fig_fire_by_state(fire),
        "03_lag_correlation": fig_lag_correlation(t, frp),
        "04_wind_rose": fig_wind_rose(t, w),
        "05_pm_vs_blh": fig_pm_vs_blh(t, w, frp),
        "06_diwali": fig_diwali(t, frp),
        "07_coverage": fig_coverage(),
        "missing_hour_profile": missing_hour_profile(),
    }
