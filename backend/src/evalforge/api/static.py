"""Serves the built dashboard under /app/, from the same origin as the API it calls."""

from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse, RedirectResponse, Response

from evalforge.errors import InfraError, NotFound
from evalforge.settings import get_settings

router = APIRouter(include_in_schema=False)
_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; "
        "form-action 'self'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
}
_KEEP = {"Cache-Control": "public, max-age=31536000, immutable"}  # the build puts a hash in each asset's name
_CHECK = {"Cache-Control": "no-cache"}


@router.get("/")
@router.get("/app")
def to_dashboard() -> RedirectResponse:
    return RedirectResponse("/app/")


@router.get("/app/{path:path}")
def dashboard(path: str) -> Response:
    root = Path(get_settings().frontend_dist).resolve()
    index = root / "index.html"
    if not index.is_file():
        raise InfraError("The dashboard is not built. Run 'npm ci && npm run build' in the frontend folder.")
    # Only names from the build itself are ever opened, so no path can lead anywhere else.
    built = {f.relative_to(root).as_posix(): f for f in root.rglob("*") if f.is_file()}
    if path in built and path != "index.html":
        keep = _KEEP if path.startswith("assets/") else _CHECK
        return FileResponse(built[path], headers=_HEADERS | keep)
    # A page address such as /app/p/1/runs has no file: the page's own router reads it.
    if path.startswith("assets/") or "." in path.rpartition("/")[2] or "\\" in path or ".." in path:
        raise NotFound("File not found")
    return FileResponse(index, headers=_HEADERS | _CHECK)
