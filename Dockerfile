# como harness image for Cloud Run jobs.
# Build from the repo root: docker build -t como:local .
FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
        bash \
        ca-certificates \
        curl \
        git \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt pyproject.toml README.md ./
COPY src ./src
COPY docker/entrypoint.sh /entrypoint.sh

RUN pip install --no-cache-dir -r requirements.txt \
    && pip install --no-cache-dir -e . \
    && chmod +x /entrypoint.sh

# Cloud Run captures stdout. Keep a file too for the life of the job container.
ENV COMO_LOG_STDOUT=true \
    PYTHONUNBUFFERED=1 \
    SANDBOX_MODE=gcr \
    TRACING_ENABLED=true

ENTRYPOINT ["/entrypoint.sh"]
