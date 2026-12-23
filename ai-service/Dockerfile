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

# 3) Never run as root. The service stores nothing, so it needs no volume.
RUN useradd --create-home --uid 10001 appuser
USER appuser
ENV PATH="/app/.venv/bin:$PATH" \
    PYDANTIC_AI_NO_BANNER=1
EXPOSE 8001
# A host such as Railway chooses the port with PORT.
CMD ["sh", "-c", "exec fastapi run app/main.py --host 0.0.0.0 --port ${PORT:-8001}"]
