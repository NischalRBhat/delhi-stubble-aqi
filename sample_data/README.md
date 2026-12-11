# sample_data/

`snapshot/` holds **derived outputs only** (ADR-011), written by `uv run python -m aqi.snapshot`:
forecasts of the registered models, the Delhi daily PM2.5 median, daily attribution shares,
a 0.1° daily grid of fire-detection counts (in-season days), daily path wind, what-if
nowcasts, simplified region outlines, and a model-health report. It contains no raw FIRMS,
OpenAQ or Open-Meteo rows.

It lets the dashboard run without PostgreSQL, API keys or model files:

```powershell
$env:AQI_DATA_DIR = "sample_data/snapshot"; uv run streamlit run app/dashboard.py
```

**Credits.** Fire data: NASA FIRMS (VIIRS NOAA-20). We acknowledge the use of data and imagery
from NASA's Fire Information for Resource Management System (FIRMS), part of NASA's Earth
Science Data and Information System (ESDIS). Air quality: OpenAQ, originally from CPCB (India);
only a city-wide daily median derived by this project is included. Weather data by [Open-Meteo.com](https://open-meteo.com/)
(ECMWF ERA5 and IFS, [CC BY 4.0](https://open-meteo.com/en/licence)); changed: only a derived daily
wind feature (path average at 100 m) is included. Boundaries:
made with Natural Earth. No endorsement by any of these providers is implied.
Research project, not an official air-quality advisory.
