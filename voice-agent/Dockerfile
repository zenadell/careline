# syntax=docker/dockerfile:1
# The voice agent on LiveKit's server. How to upload it: README, "Running her on LiveKit's server".
FROM ghcr.io/astral-sh/uv:python3.11-bookworm-slim

# Compiling now makes her wake up faster: the free plan switches her off between two calls.
ENV PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
# Not secrets. The only secret is GOOGLE_API_KEY; LiveKit adds its own three.
# CARELINE_BACKEND=http: she never falls back to the offline demo, with its own patients and its own family calls.
# CARELINE_CALL_LOGS=1: the log goes home over the private line, and the backend throws it away unless it is testing.
ENV CARELINE_AGENT_NAME=careline-server CARELINE_BACKEND=http CARELINE_WARM_CALLS=1 CARELINE_CALL_LOGS=1 \
    GEMINI_LIVE_MODEL=gemini-live-1 GEMINI_THINKING=minimal

RUN useradd --create-home --uid 10001 careline
WORKDIR /app
RUN chown careline /app
USER careline

COPY --chown=careline pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project
COPY --chown=careline src ./src
COPY --chown=careline sounds ./sounds
RUN uv sync --locked --no-dev && .venv/bin/python -m careline_voice.worker download-files

CMD [".venv/bin/python", "-m", "careline_voice.worker", "start"]
