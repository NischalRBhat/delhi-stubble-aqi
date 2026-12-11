"""Texts shared by the API and the static snapshot backend (one wording everywhere)."""

DISCLAIMER = (
    "Research project, not an official air-quality advisory. Attribution shares are "
    "model-based associations, not a chemical source apportionment."
)
CREDITS = (
    "Data: NASA FIRMS (VIIRS active fires), OpenAQ (originally CPCB, India), Open-Meteo "
    "(ECMWF ERA5 and IFS, CC BY 4.0), Natural Earth. Only derived outputs are served: no raw rows."
)
ATTRIBUTION_NOTES = {
    "pm_lags": "Conservative lower bound; passed 3 of 4 validity checks.",
    "main": "Unvalidated upper bound; failed the east-wind placebo and literature checks.",
}
WHATIF_NOTE = (
    "In-sample nowcast (pm_lags variant); PM2.5 lags stay as observed, so the effect is a "
    "conservative lower bound."
)
