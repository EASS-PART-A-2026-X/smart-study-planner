# syntax=docker/dockerfile:1
FROM python:3.14-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.5 /uv /uvx /bin/
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_NO_CACHE=1 \
    UV_NO_DEV=1 \
    UV_PYTHON_DOWNLOADS=0 \
    PYTHONUNBUFFERED=1 \
    TZ=Asia/Jerusalem
WORKDIR /app

# 1) Dependencies only: cached until uv.lock changes.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-install-project

# 2) Application code.
COPY . /app
RUN uv sync --locked

# 3) Never run as root. /app/data holds the SQLite volume.
RUN useradd --create-home --uid 10001 appuser \
    && mkdir -p /app/data && chown appuser /app/data
USER appuser
# Two memory pools, not one per thread: otherwise every thread that has hashed a
# password keeps its 16 MB (see app/auth.py).
ENV PATH="/app/.venv/bin:$PATH" \
    MALLOC_ARENA_MAX=2
EXPOSE 8000
CMD ["sh", "start.sh"]
