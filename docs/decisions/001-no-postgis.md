# ADR-001: No PostGIS; spatial work in Python

- **Date:** 2026-12-02 · **Status:** accepted

**Context.** The local server is PostgreSQL 19, and no PostGIS build is installed for it. The spatial needs are small: point-in-polygon state tagging, plus distance and bearing from Delhi.

**Decision.** Store lat/lon as plain `double precision` columns and polygons as WKT in `ref.states`. Do the spatial work in Python with shapely/geopandas (`sjoin`) and NumPy haversine and bearing functions.

**Consequences.** No database dependency on an extension that may not exist, and Docker/hosted Postgres stays simple. Spatial queries in SQL aren't possible; if they are ever needed, add PostGIS and `geom` columns in a new migration.
