# syntax=docker/dockerfile:1
# Hugging Face Space: the API and the web app in one container.
# Only the web app (port 7860) is reachable from outside; the API listens on 127.0.0.1.

# ---- web app build ----
FROM node:22-slim AS web
WORKDIR /web
ENV NEXT_TELEMETRY_DISABLED=1 \
    FRAME_ANCESTORS="'self' https://huggingface.co"
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---- runtime ----
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HOME=/home/user \
    HF_HOME=/home/user/.cache/hf \
    FASTEMBED_CACHE_PATH=/home/user/.cache/fastembed \
    NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# Node runtime for the standalone Next.js server (no npm needed at run time)
COPY --from=web /usr/local/bin/node /usr/local/bin/node

# Spaces run containers as uid 1000
RUN useradd --create-home --uid 1000 user
WORKDIR /home/user/app

COPY backend/pyproject.toml backend/pyproject.toml
RUN pip install --upgrade pip && pip install ./backend
COPY --chown=user backend/app backend/app

COPY --from=web --chown=user /web/.next/standalone web
COPY --from=web --chown=user /web/.next/static web/.next/static
COPY --from=web --chown=user /web/public web/public
COPY --chown=user start.sh start.sh

USER user
# Warm model caches at build time so the Space starts without downloading models
RUN python -c "from rapidocr_onnxruntime import RapidOCR; RapidOCR()" \
    && python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5')"

EXPOSE 7860
CMD ["sh", "start.sh"]
