"""Streamlit dashboard (PLAN 6.2, ADR-009, ADR-011). Reads everything through the API, or
from a static snapshot of derived outputs when AQI_DATA_DIR is set (public deployment).

uv run uvicorn aqi.api.main:app --port 8000
uv run streamlit run app/dashboard.py            # AQI_API_URL overrides http://127.0.0.1:8000
$env:AQI_DATA_DIR = "sample_data/snapshot"; uv run streamlit run app/dashboard.py   # no DB/API

Pages are chosen with the sidebar or the `?page=` query parameter
(today | fires | season | whatif | health | about).
"""

from __future__ import annotations

import math
import os
from datetime import date, timedelta

import httpx
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from aqi.constants import INK, SERIES
from aqi.naqi import CATEGORIES

API = os.environ.get("AQI_API_URL", "http://127.0.0.1:8000").rstrip("/")
DATA_DIR = os.environ.get("AQI_DATA_DIR")  # static snapshot mode (ADR-011)
PLOTLY_CONFIG = {"displayModeBar": False}  # the toolbar covers chart titles on phones
FIRE, MODEL, OTHER, GRID = SERIES[1], SERIES[0], "#b9b9b9", "#e6e6e6"
SEASONS = [2018, 2019, 2020, 2021, 2025, 2026]
DISCLAIMER = (
    "Research project, not an official air-quality advisory. Shares are model-based "
    "associations, not a chemical source apportionment."
)
CREDITS = (
    "Data: NASA FIRMS · OpenAQ (originally CPCB, India) · weather data by "
    "[Open-Meteo.com](https://open-meteo.com/) (ECMWF ERA5 and IFS, CC BY 4.0) · "
    "Natural Earth. No endorsement by these providers is implied."
)

st.set_page_config(page_title="Delhi stubble smoke & PM2.5", layout="wide")


class ApiError(RuntimeError):
    pass


@st.cache_resource(show_spinner=False)
def static_backend():
    from aqi.static import StaticBackend

    return StaticBackend(DATA_DIR)


@st.cache_data(ttl=600, show_spinner=False)
def api(path: str, **params) -> dict | list:
    if DATA_DIR:
        from aqi.static import NotFound

        try:
            return static_backend().get(path, **params)
        except NotFound:
            return {}
    try:
        r = httpx.get(
            f"{API}{path}", params={k: v for k, v in params.items() if v is not None}, timeout=20
        )
    except httpx.HTTPError as exc:
        raise ApiError(
            f"API not reachable at {API} ({type(exc).__name__}). Start it with "
            "`uv run uvicorn aqi.api.main:app --port 8000`."
        ) from exc
    if r.status_code == 404:
        return {}
    if r.status_code >= 400:
        raise ApiError(f"{path}: HTTP {r.status_code} {r.text[:200]}")
    return r.json()


def season_range(season: int) -> tuple[date, date]:
    return date(season, 9, 15), date(season, 12, 15)


def wrap_title(title: str, width: int = 48) -> str:
    """Break long chart titles into lines (plotly does not wrap; phones clipped them)."""
    lines, cur = [], ""
    for word in title.split():
        if cur and len(cur) + 1 + len(word) > width:
            lines.append(cur)
            cur = word
        else:
            cur = f"{cur} {word}".strip()
    return "<br>".join([*lines, cur])


def layout(fig: go.Figure, title: str, y: str, height: int = 360) -> go.Figure:
    fig.update_layout(
        title={"text": wrap_title(title), "x": 0, "font": {"size": 15, "color": INK}},
        template="plotly_white",
        height=height,
        margin={"l": 10, "r": 10, "t": 50 + 20 * wrap_title(title).count("<br>"), "b": 10},
        hovermode="x unified",
        legend={"orientation": "h", "y": -0.12, "x": 0, "xanchor": "left", "yanchor": "top"},
        font={"color": INK},
    )
    fig.update_yaxes(title=y, gridcolor=GRID, zeroline=False)
    fig.update_xaxes(gridcolor=GRID, showgrid=False)
    return fig


def card(title: str, item: dict) -> str:
    c = item["category"] or {"name": "–", "colour": "#dddddd", "text": INK}
    alert = (
        "<div style='margin-top:6px;font-weight:600'>⚠ Severe-day alert</div>"
        if item["alert"]
        else ""
    )
    return (
        f"<div style='background:{c['colour']};color:{c['text']};border-radius:10px;"
        f"margin-bottom:10px;padding:14px 16px;min-height:150px'>"
        f"<div style='font-size:13px;opacity:.9'>{title}</div>"
        f"<div style='font-size:34px;font-weight:700;line-height:1.2'>{item['p50']:.0f} "
        f"<span style='font-size:14px;font-weight:400'>µg/m³</span></div>"
        f"<div style='font-size:16px;font-weight:600'>{c['name']}</div>"
        f"<div style='font-size:13px'>80% range {item['p10']:.0f}–{item['p90']:.0f} · "
        f"P(severe) {100 * (item['p_severe'] or 0):.0f}%</div>{alert}</div>"
    )


# ---------------------------------------------------------------- pages


def page_today() -> None:
    st.header("Forecast")
    h = api("/health")
    latest = h.get("latest_issue_date")
    if not latest:
        st.warning("No stored forecasts yet (run `python -m aqi.models.predict`).")
        return
    latest = date.fromisoformat(latest)
    st.caption(
        f"Forecasts of the final models (trained on data before 2025, so out of sample for "
        f"2025–26), updated by the daily refresh; latest issue day {latest:%d %b %Y}. "
        "Not an official advisory."
    )
    d = st.date_input(
        "Issue day (forecast made 18:00 IST)", latest, min_value=date(2025, 2, 19), max_value=latest
    )
    fc = api("/forecast", issue_date=d.isoformat())
    if not fc:
        st.info("No forecast for this day (no recent PM2.5 data to start from).")
        return
    cols = st.columns(3)
    for col, item in zip(cols, fc["items"], strict=True):
        col.markdown(
            card(
                f"{date.fromisoformat(item['target_date']):%a %d %b} · "
                f"{item['horizon']} day{'s' if item['horizon'] > 1 else ''} ahead",
                item,
            ),
            unsafe_allow_html=True,
        )
    # context: last 30 days observed + the next-day forecasts made for them
    start, end = d - timedelta(days=30), d + timedelta(days=3)
    obs = pd.DataFrame(api("/observed", start=start.isoformat(), end=end.isoformat()))
    ser = pd.DataFrame(
        api("/forecast/series", start=start.isoformat(), end=end.isoformat(), horizon=1)
    )
    fig = go.Figure()
    if len(ser):
        fig.add_trace(
            go.Scatter(
                x=ser["target_date"],
                y=ser["p90"],
                line={"width": 0},
                showlegend=False,
                hoverinfo="skip",
            )
        )
        fig.add_trace(
            go.Scatter(
                x=ser["target_date"],
                y=ser["p10"],
                fill="tonexty",
                fillcolor="rgba(37,125,224,0.15)",
                line={"width": 0},
                name="80% range",
                hoverinfo="skip",
            )
        )
        fig.add_trace(
            go.Scatter(
                x=ser["target_date"],
                y=ser["p50"],
                name="next-day forecast",
                line={"color": MODEL, "width": 2},
            )
        )
    if len(obs):
        fig.add_trace(
            go.Scatter(
                x=obs["date"],
                y=obs["pm25"],
                name="observed",
                mode="lines+markers",
                line={"color": INK, "width": 2},
                marker={"size": 8},
            )
        )
    fig.add_hline(
        y=250,
        line={"color": "#888888", "dash": "dash", "width": 1},
        annotation_text="Severe > 250",
        annotation_position="top left",
    )
    st.plotly_chart(
        config=PLOTLY_CONFIG,
        figure_or_data=layout(fig, "Delhi daily PM2.5: last 30 days", "PM2.5 (µg/m³)"),
        width="stretch",
    )
    legend = " · ".join(
        f"<span style='background:{c.colour};color:{c.text};padding:1px 6px;"
        f"border-radius:4px'>{c.name}</span>"
        for c in CATEGORIES
    )
    st.markdown(f"NAQI categories (24 h PM2.5): {legend}", unsafe_allow_html=True)


def page_fires() -> None:
    st.header("Fire map")
    c1, c2, c3 = st.columns([1, 3, 1])
    season = c1.selectbox("Season", SEASONS, index=3)
    lo, hi = season_range(season)
    day = c2.slider("Day", lo, hi, min(date(season, 11, 5), hi), format="DD MMM YYYY")
    conf = c3.selectbox(
        "Min. confidence",
        ["n", "h", "l"],
        format_func={"l": "low", "n": "nominal", "h": "high"}.get,
    )
    fires = api("/fires", date=day.isoformat(), min_confidence=conf)
    regions = api("/regions")
    fig = go.Figure()
    for f in regions.get("features", []):
        polys = f["geometry"]["coordinates"]
        polys = polys if f["geometry"]["type"] == "MultiPolygon" else [polys]
        for poly in polys:
            ring = poly[0]
            fig.add_trace(
                go.Scattergeo(
                    lon=[p[0] for p in ring],
                    lat=[p[1] for p in ring],
                    mode="lines",
                    line={"color": "#9a9a9a", "width": 1},
                    hoverinfo="skip",
                    showlegend=False,
                )
            )
    feats = fires.get("features", [])
    if feats:
        df = pd.DataFrame(
            [
                {
                    **x["properties"],
                    "lon": x["geometry"]["coordinates"][0],
                    "lat": x["geometry"]["coordinates"][1],
                }
                for x in feats
            ]
        )
        size = 4 + 16 * (df["frp_sum"] / max(df["frp_sum"].max(), 1)) ** 0.5
        fig.add_trace(
            go.Scattergeo(
                lon=df["lon"],
                lat=df["lat"],
                mode="markers",
                name="fires (0.1° cells)",
                marker={
                    "size": size,
                    "color": FIRE,
                    "opacity": 0.75,
                    "line": {"color": "white", "width": 1},
                },
                customdata=df[["n", "frp_sum"]],
                hovertemplate=(
                    "%{customdata[0]} detections<br>FRP %{customdata[1]:.0f} MW<extra></extra>"
                ),
            )
        )
    fig.add_trace(
        go.Scattergeo(
            lon=[77.21],
            lat=[28.61],
            mode="markers+text",
            text=["Delhi"],
            textposition="middle right",
            name="Delhi",
            marker={"size": 11, "color": INK, "symbol": "star"},
            hoverinfo="skip",
        )
    )
    wind = fires.get("properties", {}).get("path_wind")
    wind_txt = "no wind data"
    if wind:
        # arrow from upwind towards Delhi; length 0.4° per m/s, capped
        ln = min(0.4 * wind["speed"], 3.0)
        rad = math.radians(wind["from_deg"])
        x0, y0 = 77.21 + ln * math.sin(rad), 28.61 + ln * math.cos(rad)
        fig.add_trace(
            go.Scattergeo(
                lon=[x0, 77.21],
                lat=[y0, 28.61],
                mode="lines+markers",
                line={"color": MODEL, "width": 3},
                marker={"size": [0, 10], "symbol": "arrow", "angleref": "previous", "color": MODEL},
                name="path wind (100 m)",
                hoverinfo="skip",
            )
        )
        dirs = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
        wind_txt = f"wind from {dirs[round(wind['from_deg'] / 45) % 8]}, {wind['speed']:.1f} m/s"
    fig.update_geos(
        projection_type="mercator",
        lonaxis_range=[72.5, 80],
        lataxis_range=[26.5, 33.5],
        showland=True,
        landcolor="#f7f7f5",
        showcountries=False,
        showcoastlines=False,
        showframe=False,
        bgcolor="white",
    )
    p = fires.get("properties", {})
    fig.update_layout(
        height=560,
        margin={"l": 0, "r": 0, "t": 40, "b": 0},
        title={
            "text": f"{day:%d %b %Y}: {p.get('n_detections', 0):,} VIIRS "
            f"detections in {p.get('n_cells', 0):,} cells · {wind_txt}",
            "x": 0,
            "font": {"size": 15, "color": INK},
        },
        legend={"orientation": "h", "y": 0},
    )
    st.plotly_chart(config=PLOTLY_CONFIG, figure_or_data=fig, width="stretch")
    att = api("/attribution", start=day.isoformat(), end=day.isoformat())
    obs = api("/observed", start=day.isoformat(), end=day.isoformat())
    m1, m2 = st.columns(2)
    m1.metric("Delhi PM2.5 that day", f"{obs[0]['pm25']:.0f} µg/m³" if obs else "no valid data")
    share = att.get("days", [{}])[0].get("stubble_share") if att.get("days") else None
    m2.metric(
        "Fire share (conservative model)", f"{100 * share:.0f}%" if share is not None else "–"
    )
    st.caption(
        "Fire cells aggregate NASA FIRMS VIIRS NOAA-20 detections of the IST day (our "
        "derived grid; no raw points). Detections are a lower bound: clouds, haze and "
        "small or late-afternoon burns are missed."
    )


def page_season() -> None:
    st.header("Season explorer")
    c1, c2, c3 = st.columns(3)
    season = c1.selectbox("Season", SEASONS, index=4)
    variant = c2.radio(
        "Attribution model",
        ["pm_lags", "main"],
        horizontal=True,
        format_func={
            "pm_lags": "conservative (validated)",
            "main": "upper bound (not validated)",
        }.get,
    )
    horizon = c3.radio("Forecast horizon (days)", [1, 2, 3], horizontal=True)
    lo, hi = season_range(season)
    att = api("/attribution", start=lo.isoformat(), end=hi.isoformat(), variant=variant)
    days = pd.DataFrame(att.get("days", []))
    if len(days):
        fig = go.Figure()
        fig.add_trace(
            go.Bar(
                x=days["date"],
                y=days["pm25_nofire"],
                name="other sources (model)",
                marker={"color": OTHER, "line": {"color": "white", "width": 1}},
            )
        )
        fig.add_trace(
            go.Bar(
                x=days["date"],
                y=days["fire_ugm3"].clip(lower=0),
                name="fire part (model)",
                marker={"color": FIRE, "line": {"color": "white", "width": 1}},
                customdata=100 * days["stubble_share"],
                hovertemplate="%{y:.0f} µg/m³ (%{customdata:.0f}%)",
            )
        )
        fig.add_trace(
            go.Scatter(
                x=days["date"],
                y=days["pm25_obs"],
                name="observed",
                mode="lines",
                line={"color": INK, "width": 2},
            )
        )
        fig.update_layout(barmode="stack", bargap=0.15)
        st.plotly_chart(
            config=PLOTLY_CONFIG,
            figure_or_data=layout(
                fig,
                f"Season {season}: model PM2.5 split into fire part and the rest",
                "PM2.5 (µg/m³)",
                400,
            ),
            width="stretch",
        )
        s = days.dropna(subset=["stubble_share"])
        fig2 = go.Figure()
        fig2.add_trace(
            go.Scatter(
                x=s["date"],
                y=100 * s["share_hi"],
                line={"width": 0},
                showlegend=False,
                hoverinfo="skip",
            )
        )
        fig2.add_trace(
            go.Scatter(
                x=s["date"],
                y=100 * s["share_lo"],
                fill="tonexty",
                fillcolor="rgba(244,114,48,0.18)",
                line={"width": 0},
                name="90% band",
                hoverinfo="skip",
            )
        )
        fig2.add_trace(
            go.Scatter(
                x=s["date"],
                y=100 * s["stubble_share"],
                name="daily share",
                line={"color": FIRE, "width": 2},
            )
        )
        st.plotly_chart(
            config=PLOTLY_CONFIG,
            figure_or_data=layout(fig2, "Daily fire share of PM2.5", "share (%)", 280),
            width="stretch",
        )
        st.caption(att.get("note", ""))
    ser = pd.DataFrame(
        api("/forecast/series", start=lo.isoformat(), end=hi.isoformat(), horizon=horizon)
    )
    if len(ser):
        fig3 = go.Figure()
        fig3.add_trace(
            go.Scatter(
                x=ser["target_date"],
                y=ser["p90"],
                line={"width": 0},
                showlegend=False,
                hoverinfo="skip",
            )
        )
        fig3.add_trace(
            go.Scatter(
                x=ser["target_date"],
                y=ser["p10"],
                fill="tonexty",
                fillcolor="rgba(37,125,224,0.15)",
                line={"width": 0},
                name="80% range",
                hoverinfo="skip",
            )
        )
        fig3.add_trace(
            go.Scatter(
                x=ser["target_date"],
                y=ser["p50"],
                name="forecast",
                line={"color": MODEL, "width": 2},
            )
        )
        fig3.add_trace(
            go.Scatter(
                x=ser["target_date"],
                y=ser["observed"],
                name="observed",
                mode="lines+markers",
                line={"color": INK, "width": 2},
                marker={"size": 8},
            )
        )
        st.plotly_chart(
            config=PLOTLY_CONFIG,
            figure_or_data=layout(
                fig3, f"Forecast {horizon} day(s) ahead vs observed", "PM2.5 (µg/m³)"
            ),
            width="stretch",
        )
    else:
        st.info(
            "Stored forecasts exist for 2025 onwards only (the final models were trained on "
            "earlier seasons)."
        )
    if len(days):
        with st.expander("Table"):
            st.dataframe(days, hide_index=True, width="stretch")


def page_whatif() -> None:
    st.header("What if fewer fields were burned?")
    c1, c2 = st.columns([1, 2])
    d = c1.date_input(
        "Day", date(2021, 11, 5), min_value=date(2018, 9, 15), max_value=date(2026, 11, 27)
    )
    pct = c2.slider("Reduce fires by (%)", 0, 100, 50, step=10)
    r = api("/whatif", date=d.isoformat(), reduction_pct=pct)
    if not r:
        st.info("No features for this day.")
        return
    m1, m2, m3 = st.columns(3)
    m1.metric("Nowcast with actual fires", f"{r['pm25_pred']:.0f} µg/m³")
    if r["pm25_scenario"] is None:
        st.warning("Fire data missing for this day (FIRMS outage).")
        return
    m2.metric(
        f"Fires reduced by {pct}%",
        f"{r['pm25_scenario']:.0f} µg/m³",
        f"{r['pm25_scenario'] - r['pm25_pred']:.0f}",
        delta_color="inverse",
    )
    m3.metric("No residue burning", f"{r['pm25_nofire']:.0f} µg/m³")
    curve = [api("/whatif", date=d.isoformat(), reduction_pct=p) for p in range(0, 101, 10)]
    fig = go.Figure(
        go.Scatter(
            x=list(range(0, 101, 10)),
            y=[c["pm25_scenario"] for c in curve],
            mode="lines+markers",
            line={"color": FIRE, "width": 2},
            marker={"size": 8},
            name="nowcast",
            hovertemplate="%{x}% fewer fires: %{y:.0f} µg/m³",
        )
    )
    fig.add_vline(x=pct, line={"color": "#888888", "width": 1, "dash": "dot"})
    fig.update_xaxes(title="fire reduction (%)")
    st.plotly_chart(
        config=PLOTLY_CONFIG,
        figure_or_data=layout(
            fig, f"{d:%d %b %Y}: predicted PM2.5 as fires are reduced", "PM2.5 (µg/m³)", 320
        ),
        width="stretch",
    )
    st.caption(
        r["note"] + " Fire features move linearly towards early-September levels; the "
        "model is the attribution nowcast, not a policy simulator. Tree models respond in "
        "steps, so the curve is not perfectly smooth."
    )


def page_about() -> None:
    st.header("About and method")
    st.markdown("""
**Question.** How much of Delhi's October–November PM2.5 is associated with crop-residue fires in
Punjab and Haryana, and can bad-air days be forecast 1–3 days ahead?

**Data.** NASA FIRMS VIIRS active fires; Delhi PM2.5 from OpenAQ (CPCB stations), as the daily
median over valid sites; ECMWF ERA5 weather via Open-Meteo. Gaps (for example no city-wide PM2.5
from late 2022 to January 2025) are left as gaps, never filled in.

**Forecast.** LightGBM per horizon, validated leave-one-season-out on 2018–2021 and tested once
on the locked 2025 season. 80% ranges are split-conformal. On 2025 the gain over persistence was
2–15%, much smaller than in cross-validation, probably because fire detections fell sharply.

**Attribution.** A same-day model of PM2.5 is re-run with fire features set to early-September
levels; the difference is the fire part. The conservative model (with yesterday's PM2.5) passed
3 of 4 pre-registered checks and is shown by default; it is a lower bound. A model without PM2.5
inputs gives higher shares but failed two checks.

**Limitations.** Associations under model assumptions, not chemical source apportionment. Wind
transport is a proxy, not trajectories. Satellites miss small, cloudy or late-afternoon fires.
Residue burning is driven by narrow sowing windows and economics; this project does not blame
farmers, states or agencies.
""")
    st.markdown(
        f"**Credits.** {CREDITS} We acknowledge the use of data from NASA's Fire "
        "Information for Resource Management System (FIRMS), part of NASA's Earth "
        "Science Data and Information System (ESDIS). Weather data by Open-Meteo.com "
        "(CC BY 4.0). Made with Natural Earth."
    )


STATUS = {
    "success": "✓ success",
    "partial": "⚠ partial",
    "failed": "✕ failed",
    "running": "… running",
}


def mae_figure(series: list[dict], h: dict, title: str) -> go.Figure:
    fig = go.Figure()
    if series:
        s = pd.DataFrame(series)
        s["date"] = pd.to_datetime(s["date"])
        s = s.set_index("date").asfreq("D").reset_index()  # gaps stay gaps
        fig.add_scatter(
            x=s["date"],
            y=s["mae7"],
            mode="lines",
            line={"color": MODEL, "width": 2},
            name="rolling 7-day MAE",
            connectgaps=False,
            customdata=s["n"],
            hovertemplate="%{y:.1f} µg/m³ (%{customdata} days)<extra></extra>",
        )
    for y, dash, label in (
        (h["loso_mae"], "dot", "LOSO MAE"),
        (h["threshold"], "dash", "retrain threshold (1.3×)"),
    ):
        fig.add_hline(
            y=y,
            line={"color": "#8a8a8a", "width": 1, "dash": dash},
            annotation_text=f"{label} {y:.0f}",
            annotation_position="top left",
            annotation_font={"size": 11, "color": INK},
        )
    fig = layout(fig, title, "µg/m³", height=280)
    fig.update_layout(showlegend=False, hovermode="closest")
    return fig


def page_health() -> None:
    st.header("Model health")
    m = api("/monitoring")
    st.caption(
        "Freshness of every input, realised forecast error and feature drift. Errors use the "
        "valid Delhi daily PM2.5 of the target day; days without it are not scored."
    )
    last = m.get("last_refresh")
    c1, c2 = st.columns(2)
    if last:
        c1.metric("Last daily refresh", STATUS.get(last["status"], last["status"]))
        c1.caption(f"Run {last['id']}, window {last['window'][0]} to {last['window'][1]}")
    else:
        c1.metric("Last daily refresh", "none yet")
    c2.metric("Retrain trigger", "⚠ triggered" if m["retrain_flag"] else "✓ not triggered")
    c2.caption(f"Rule: {m['retrain_rule']}.")

    st.subheader("Data freshness")
    fr = pd.DataFrame(m["freshness"])
    fr["latest"] = fr["latest_label"].fillna("none")
    fr["status"] = fr["stale"].map({True: "⚠ stale", False: "✓ fresh"})
    fr = fr.rename(
        columns={"name": "input", "age_hours": "age (h)", "stale_after_hours": "stale after (h)"}
    )
    st.dataframe(
        fr[["input", "latest", "age (h)", "stale after (h)", "status"]],
        hide_index=True,
        width="stretch",
    )
    st.caption(
        "Daily items (features, predictions, attribution) count from the end of their IST "
        "day. ERA5 lags real time by about 5 days; live forecast weather fills the gap."
    )

    st.subheader("Realised error: rolling 7-day MAE")
    live = m["live"]
    if live["n_scored"] == 0:
        st.info(
            "No live forecast has been scored yet. Live forecasts are logged as issued by the "
            "daily refresh run after 18:30 IST and scored once the target day's PM2.5 arrives."
        )
    else:
        cols = st.columns(3)
        for col, h in zip(cols, live["horizons"], strict=True):
            col.plotly_chart(
                config=PLOTLY_CONFIG,
                figure_or_data=mae_figure(h["series"], h, f"Live · {h['horizon']} day ahead"),
                width="stretch",
            )
    st.markdown(
        "**Retrospective** (active models re-run over 2025–2026 after the fact: out of "
        "sample, but not as issued)"
    )
    cols = st.columns(3)
    for col, h in zip(cols, m["retrospective"]["horizons"], strict=True):
        col.plotly_chart(
            config=PLOTLY_CONFIG,
            figure_or_data=mae_figure(h["series"], h, f"{h['horizon']} day ahead"),
            width="stretch",
        )

    st.subheader("Feature drift (PSI)")
    d = m["drift"]
    st.caption(
        f"Top 10 features of the 1-day model by gain, last 30 issue days ({d['n_current']} rows, "
        f"{d['window'][0]} to {d['window'][1]}) vs {d['reference']} ({d['n_reference']} rows). "
        "'noise' is the PSI a window this small reaches with no drift (95th percentile of "
        "resamples); levels: ok < max(0.1, noise) ≤ warn < max(0.25, noise) ≤ alert."
    )
    df = pd.DataFrame(d["features"])
    df["level"] = df["level"].map({"ok": "✓ ok", "warn": "⚠ warn", "alert": "⚠ alert"}).fillna("–")
    df = df.rename(columns={"noise95": "noise", "cur_mean": "mean now", "ref_mean": "mean ref"})
    st.dataframe(
        df[["feature", "psi", "noise", "level", "mean now", "mean ref"]],
        hide_index=True,
        width="stretch",
    )
    st.caption(
        "Drift in PM and fire features mostly reflects a different season (2025–26 had far "
        "fewer fire detections), not a broken pipeline; see the model card."
    )


PAGES = {
    "today": ("Forecast", page_today),
    "fires": ("Fire map", page_fires),
    "season": ("Season explorer", page_season),
    "whatif": ("What-if", page_whatif),
    "health": ("Model health", page_health),
    "about": ("About / method", page_about),
}


def main() -> None:
    keys = list(PAGES)
    q = st.query_params.get("page", "today")
    st.sidebar.title("Delhi stubble smoke & PM2.5")
    key = st.sidebar.radio(
        "Page", keys, index=keys.index(q) if q in keys else 0, format_func=lambda k: PAGES[k][0]
    )
    st.query_params["page"] = key
    st.sidebar.caption(DISCLAIMER)
    if DATA_DIR:
        st.sidebar.info(
            f"Static snapshot of {static_backend().meta['created_at'][:10]}: forecasts and "
            "attribution as of that day; not updated live."
        )
    try:
        PAGES[key][1]()
    except ApiError as exc:
        st.error(str(exc))
    st.divider()
    st.caption(f"{DISCLAIMER} {CREDITS}")


main()
