# ---- build the React dashboard
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ---- Python runtime (FastAPI serves API + built SPA)
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8080 APP_ENV=cloud STATIC_DIR=/app/static PRICE_TABLE_PATH=/app/backend/pricing.json
# Apply Debian security updates (fixes e.g. openssl/zstd HIGH CVEs present in the base image at scan time).
RUN apt-get update && apt-get upgrade -y --no-install-recommends && apt-get clean && rm -rf /var/lib/apt/lists/*
WORKDIR /app/backend
COPY backend/requirements.txt ./
# pip is not needed at runtime; removing it also removes its vendored msgpack/urllib3/setuptools copies.
RUN pip install --no-cache-dir -r requirements.txt && pip uninstall -y pip
COPY backend/app ./app
COPY benchmarks/fixtures/benchmark.json benchmarks/fixtures/demo.json /app/benchmarks/fixtures/
COPY backend/pricing.json ./pricing.json
COPY --from=web /web/dist /app/static
RUN useradd -r -u 10001 app && chown -R app /app
USER app
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --workers 1"]
