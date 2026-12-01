# PRATISAAD backend. Build from the REPOSITORY ROOT (the drill scenario lives in ../simulator):
#   docker build -f backend/Dockerfile -t pratisaad-api .
#   docker run -p 8000:8000 --env-file backend/.env -v pratisaad-data:/data pratisaad-api
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# libgomp1: OpenMP runtime needed by LightGBM (compared in the SLA model card)
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app/backend
COPY backend/requirements.txt .
RUN pip install -r requirements.txt

COPY backend/ .
COPY simulator/ /app/simulator/

# SQLite on a mountable volume. Without a volume the database is re-seeded from the CSVs on start.
ENV DATABASE_URL=sqlite:////data/pratisaad.db
RUN mkdir -p /data && useradd --create-home --uid 10001 app && chown -R app /data /app
USER app

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s CMD python -c "import urllib.request,os; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8000\")}/api/health')"
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers"]
