FROM python:3.12-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /usr/local/bin/uv

WORKDIR /app
ENV PATH="/app/.venv/bin:${PATH}" PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends fonts-noto-cjk libgomp1 libstdc++6 \
    && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-cache

COPY api/ api/
COPY worker/ worker/
COPY migrations/ migrations/
COPY migrate.py ./
COPY tests/fixtures/harbor-zh.json tests/fixtures/
RUN useradd --create-home --uid 10001 parallelleaf \
    && install -d -o parallelleaf -g parallelleaf /data/books
USER parallelleaf
