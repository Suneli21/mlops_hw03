FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

WORKDIR /app

COPY pyproject.toml uv.lock ./

RUN pip install --no-cache-dir uv && uv sync --frozen

COPY alembic.ini ./
COPY migrations/ ./migrations/
COPY src/ ./src/
COPY tools/ ./tools/
COPY configs/ ./configs/
COPY data/ ./data/
COPY tests/ ./tests/

ENV PATH="/app/.venv/bin:$PATH" PYTHONPATH="/app/src"

EXPOSE 8000

CMD ["uvicorn", "nimbusdesk.main:app", \
     "--app-dir", "src", \
     "--host", "0.0.0.0", \
     "--port", "8000"]