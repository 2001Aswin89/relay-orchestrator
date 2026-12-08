"""Relay HTTP API (FastAPI). S00: liveness only."""

from fastapi import FastAPI

app = FastAPI(title="Relay", version="0.1.0")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}
