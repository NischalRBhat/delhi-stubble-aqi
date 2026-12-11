# Public dashboard in static-snapshot mode (ADR-011): no database, API keys or ML stack.
#   docker compose up        -> http://127.0.0.1:8501
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN useradd --create-home --uid 10001 app
WORKDIR /app

COPY app/requirements.txt app/requirements.txt
RUN pip install -r app/requirements.txt

COPY .streamlit/ .streamlit/
COPY src/aqi/ src/aqi/
COPY app/ app/
COPY scripts/check_public.py scripts/check_public.py
COPY sample_data/ sample_data/

USER app
EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=4)"

# 0.0.0.0 inside the container only; compose publishes it on the host's 127.0.0.1
CMD ["streamlit", "run", "app/public.py", "--server.address=0.0.0.0", "--server.port=8501"]
