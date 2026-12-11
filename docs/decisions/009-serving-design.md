# ADR-009: The dashboard reads through the API; the fire map uses our own aggregated grid

- **Date:** 2026-12-10 · **Status:** accepted (user decision at the start of Phase 6)

**Context.**
- PLAN §15 left open whether the Streamlit dashboard reads from the FastAPI service or
  directly from PostgreSQL.
- PLAN 6.1 specified `GET /fires` returning raw FIRMS fire points. The project's licensing rules (docs/data_sources.md) say our API
  serves only our own derived outputs and must not mirror FIRMS, OpenAQ or Open-Meteo data, and
  that raw rows stay local.

**Decision.**
1. **The dashboard calls the API** over HTTP (httpx, cached with `st.cache_data`).
   - There is one data path, so the API is exercised by real use.
   - The dashboard needs no database credentials and can be deployed on its own later.
   - The API base URL comes from the `AQI_API_URL` environment variable (default
     `http://127.0.0.1:8000`).
2. **`GET /fires` returns a derived grid, not raw points.**
   - Content: VIIRS NOAA-20 detections (SP + NRT) per IST day, aggregated to 0.1° cells (about
     11 km), with the detection count and total FRP per cell. A minimum confidence can be set.
   - No row-level FIRMS data leaves the database.
   - The same rule applies to every endpoint:
     - Weather appears only as our derived daily path-wind vector.
     - Air quality appears only as our Delhi daily median series (with p25/p75 and site
       count), not as station rows.
3. **The API only reads.**
   - Forecasts come from `ml.predictions`, written by `python -m aqi.models.predict` from the
     active models in `ml.model_registry`.
   - The what-if endpoint re-predicts with a saved attribution nowcast. Nothing is trained in
     the API.

**Consequences.**
- Running the dashboard locally needs two processes (uvicorn + streamlit).
- The fire map shows cells rather than exact pixels. That is enough to show where burning is,
  and it is what we can publish later without re-checking licences.
- Live forecasts start in Phase 7. Until then, `ml.predictions` holds out-of-sample forecasts
  from the final models for issue days from 2025-01-01 (models trained on data before 2025).
