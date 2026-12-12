# syntax=docker/dockerfile:1
# Stages: base (deps) -> dev (pytest, ruff) -> tools (+ Docker CLI); base -> runtime.
# console (Node) builds the React app that runtime serves at /console.

FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

FROM base AS dev
COPY requirements-dev.txt .
RUN pip install -r requirements-dev.txt
COPY . .

FROM dev AS tools
COPY --from=docker:27-cli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=docker:27-cli /usr/local/libexec/docker/cli-plugins /usr/local/libexec/docker/cli-plugins

FROM node:22-alpine AS console
WORKDIR /console
COPY console/package.json console/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY console/ ./
RUN npm run build

FROM base AS runtime
COPY . .
COPY --from=console /console/dist /app/console/dist
RUN useradd --create-home --uid 1000 relay && chown -R relay /app
USER relay
EXPOSE 8080
CMD ["uvicorn", "relay.api.main:app", "--host", "0.0.0.0", "--port", "8080"]
