FROM python:3.13-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Security: upgrade base OS packages (closes CVEs like CVE-2026-42945 in underlying libs)
# Install only required runtime deps, clean apt cache in same layer
RUN apt-get update && apt-get upgrade -y && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/* \
    && apt-get clean

COPY backend/requirements.txt .
# Upgrade pip/setuptools/wheel first (security), then install deps; prefer-binary avoids compiling pandas/numpy
RUN pip install --upgrade pip setuptools wheel && \
    pip install --no-cache-dir --prefer-binary -r requirements.txt

COPY MLOPS /app/MLOPS
COPY backend /app/backend

# ── Non-root user (production hardening) ──────────────────────────
RUN addgroup --system traderia && adduser --system --ingroup traderia traderia \
    && chown -R traderia:traderia /app
USER traderia

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
