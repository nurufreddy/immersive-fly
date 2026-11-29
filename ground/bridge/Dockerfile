# syntax=docker/dockerfile:1

# The telemetry bridge (fly-bridge). Works on arm64 and amd64.

# Build stage: uv installs the exact package versions from uv.lock into /app/.venv.
FROM python:3.12-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /app
# Packages first, so a code change does not reinstall them.
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-dev --no-install-project
COPY README.md ./
COPY src ./src
RUN uv sync --locked --no-dev --no-editable

# Runtime stage: the same Python image with only the finished environment.
FROM python:3.12-slim
RUN useradd --create-home --shell /usr/sbin/nologin bridge \
    && mkdir -p /data/logs \
    && chown bridge /data/logs
COPY --from=build /app/.venv /app/.venv
USER bridge
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    FLY_WS_HOST=0.0.0.0 \
    FLY_CONTROLS_HOST=0.0.0.0 \
    FLY_HEAD_HOST=0.0.0.0 \
    FLY_LOG_DIR=/data/logs
EXPOSE 8765 8766/udp 8767/udp
ENTRYPOINT ["fly-bridge"]
