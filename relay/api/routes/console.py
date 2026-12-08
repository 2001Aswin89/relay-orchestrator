"""Serves the built React console at /console (P2). Unknown sub-paths return
index.html so client-side routes and deep links work. No auth here: the console
asks for the token and sends it on every API call."""

import os
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse

router = APIRouter(include_in_schema=False)

DEFAULT_DIST = Path(__file__).resolve().parents[3] / "console" / "dist"


def dist_dir() -> Path:
    return Path(os.environ.get("CONSOLE_DIST", DEFAULT_DIST)).resolve()


NOT_BUILT = (
    "<!doctype html><title>Relay console</title>"
    "<p>The console is not built. Run <code>npm run build</code> in <code>console/</code>"
    " or use the Docker image.</p>"
)


@router.get("/console")
def console_root() -> RedirectResponse:
    return RedirectResponse("/console/")


@router.get("/console/{path:path}")
def console(path: str):
    root = dist_dir()
    if path:
        candidate = (root / path).resolve()
        if candidate.is_file() and candidate.is_relative_to(root):
            return FileResponse(candidate)
    index = root / "index.html"
    if index.is_file():
        return FileResponse(index, media_type="text/html")
    return HTMLResponse(NOT_BUILT)
