# syntax=docker/dockerfile:1
# Build context is the repository root:  docker build -f backend/Dockerfile .

FROM node:24 AS frontend
WORKDIR /build
COPY frontend/package.json ./
COPY frontend/package-lock.json* ./
RUN if [ -f package-lock.json ]; then npm ci; else npm install; fi
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    STATIC_DIR=/app/static \
    TMP_ROOT=/tmp/clipdrop

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/app ./app
COPY --from=frontend /build/dist ./static

EXPOSE 8000
# --no-proxy-headers is mandatory: uvicorn's proxy header middleware rewrites
# scope["client"] from X-Forwarded-For before the app runs, which would let any
# caller forge its address and bypass the per-IP rate and concurrency limits.
# Client address resolution is owned by app.security.client_ip, which only
# trusts the header when TRUSTED_PROXY_HOPS is configured.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-proxy-headers"]
