# syntax=docker/dockerfile:1
# CareLine's backend on a hosted server. How to put it online: ../DEPLOY.md
FROM ghcr.io/astral-sh/uv:python3.11-bookworm-slim
ENV PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PATH="/app/.venv/bin:$PATH"

RUN useradd --create-home --uid 10001 careline
WORKDIR /app
RUN chown careline /app
USER careline

COPY --chown=careline pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY --chown=careline alembic.ini ./
COPY --chown=careline app ./app
COPY --chown=careline migrations ./migrations
COPY --chown=careline scripts ./scripts

CMD ["scripts/start-live.sh"]
