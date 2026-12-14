# syntax=docker/dockerfile:1

# Image aplikasi Laundry Kelompok 3.
# - Base slim dan dependensi terkunci (requirements.txt) agar build bisa diulang.
# - Berjalan sebagai user non-root (uid 10001); kode milik root sehingga tidak bisa diubah.
# - Versi dan commit ditanam saat build agar image bisa ditelusuri ke commit.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app \
    && mkdir -p /data /backups \
    && chown app:app /data /backups

COPY VERSION ./
COPY app ./app
# Kompilasi bytecode saat build supaya start container (dan downtime saat rilis) lebih singkat.
RUN python -m compileall -q /app/app

ARG APP_VERSION=dev
ARG GIT_COMMIT=unknown
ARG BUILD_TIME=unknown
ENV APP_VERSION=${APP_VERSION} \
    GIT_COMMIT=${GIT_COMMIT} \
    BUILD_TIME=${BUILD_TIME} \
    DATABASE_PATH=/data/laundry.db \
    BACKUP_DIR=/backups
LABEL org.opencontainers.image.title="laundry-app" \
      org.opencontainers.image.description="Pencatatan Laundry - Final Project SDI Kelompok 3" \
      org.opencontainers.image.version="${APP_VERSION}" \
      org.opencontainers.image.revision="${GIT_COMMIT}" \
      org.opencontainers.image.created="${BUILD_TIME}"

USER app
EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=3s --start-period=15s --retries=3 \
  CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).status == 200 else 1)"]

CMD ["python", "-m", "app.server"]
