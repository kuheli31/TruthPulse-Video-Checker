# CPU-only image for Render Free or any Docker host. No ML frameworks are installed here.
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MALLOC_ARENA_MAX=2

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY alembic.ini .
COPY alembic ./alembic
COPY backend ./backend

RUN useradd --create-home appuser && mkdir -p data && chown appuser data
USER appuser

EXPOSE 8000
# One worker: background jobs and rate limits live in this process, and RAM is limited.
# Database migrations run at startup (see backend/database.py).
CMD ["sh", "-c", "exec uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
