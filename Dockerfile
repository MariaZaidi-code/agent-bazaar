FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app/src:/app \
    AB_HOST=0.0.0.0 \
    AB_PORT=8000

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN python -m pip install --upgrade pip \
    && python -m pip install -r requirements.txt

COPY . .

RUN useradd --create-home --shell /usr/sbin/nologin appuser \
    && mkdir -p /app/data/runtime /app/data/out \
    && chown -R appuser:appuser /app

COPY deploy/railway_entrypoint.py /usr/local/bin/railway_entrypoint.py

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD curl --fail --silent http://127.0.0.1:${AB_PORT:-8000}/readyz || exit 1

ENTRYPOINT ["python", "/usr/local/bin/railway_entrypoint.py"]
CMD ["python", "run.py"]
