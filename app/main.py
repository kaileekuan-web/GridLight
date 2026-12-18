"""GridLight Site Memo: FastAPI app."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import config, db
from .memo import build_memo
from .monitoring import diff_memos

log = logging.getLogger("gridlight")
BASE = Path(__file__).parent
app = FastAPI(title="GridLight Site Memo")
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
templates = Jinja2Templates(directory=BASE / "templates")

# Coarse US bounding box: all three connectors are US-only datasets.
LAT_RANGE, LON_RANGE = (17.0, 72.0), (-180.0, -64.0)


def _validate(lat: float, lon: float, radius_km: float) -> None:
    max_r = config.load_config()["search"]["max_radius_km"]
    if not (LAT_RANGE[0] <= lat <= LAT_RANGE[1] and LON_RANGE[0] <= lon <= LON_RANGE[1]):
        raise HTTPException(400, "Location is outside the United States; the data sources are US-only.")
    if not (0 < radius_km <= max_r):
        raise HTTPException(400, f"Radius must be between 0 and {max_r} km.")


def _create(lat: float, lon: float, radius_km: float, site_id: int | None = None) -> int:
    _validate(lat, lon, radius_km)
    log.info("building memo lat=%s lon=%s r=%s site=%s", lat, lon, radius_km, site_id)
    return db.create_run(build_memo(lat, lon, radius_km), site_id)


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> Any:
    s = config.load_config()["search"]
    return templates.TemplateResponse(request, "index.html", {"search": s})


@app.post("/run")
def run(lat: float = Form(...), lon: float = Form(...), radius_km: float = Form(...)) -> RedirectResponse:
    return RedirectResponse(f"/memo/{_create(lat, lon, radius_km)}", status_code=303)


@app.get("/memo/{run_id}", response_class=HTMLResponse)
def memo_page(request: Request, run_id: int) -> Any:
    r = db.get_run(run_id)
    if r is None:
        raise HTTPException(404, "Memo not found")
    prev = db.previous_run(r)
    diff = diff_memos(prev["memo"], r["memo"]) if prev else None
    site = db.get_site(r["site_id"]) if r["site_id"] else None
    ev = {e["id"]: e for e in r["memo"]["evidence"]}
    return templates.TemplateResponse(request, "memo.html", {"run": r, "memo": r["memo"], "diff": diff,
                                                              "prev": prev, "site": site, "ev": ev})


@app.post("/memo/{run_id}/approve")
def approve(run_id: int, reviewer: str = Form(...), comments: str = Form("")) -> RedirectResponse:
    if not reviewer.strip():
        raise HTTPException(400, "Reviewer name is required.")
    if db.get_run(run_id) is None:
        raise HTTPException(404, "Memo not found")
    if not db.approve_run(run_id, reviewer.strip(), comments.strip()):
        raise HTTPException(409, "Memo is already approved.")
    return RedirectResponse(f"/memo/{run_id}", status_code=303)


@app.post("/memo/{run_id}/save-site")
def save_site(run_id: int, name: str = Form(...)) -> RedirectResponse:
    r = db.get_run(run_id)
    if r is None:
        raise HTTPException(404, "Memo not found")
    if r["site_id"] is not None:
        raise HTTPException(409, "Already saved.")
    if not name.strip():
        raise HTTPException(400, "Name required.")
    db.save_site(run_id, name.strip())
    return RedirectResponse(f"/memo/{run_id}", status_code=303)


@app.get("/sites", response_class=HTMLResponse)
def sites(request: Request) -> Any:
    return templates.TemplateResponse(request, "saved_sites.html", {"sites": db.list_sites()})


@app.post("/sites/{site_id}/rerun")
def rerun(site_id: int) -> RedirectResponse:
    s = db.get_site(site_id)
    if s is None:
        raise HTTPException(404, "Site not found")
    return RedirectResponse(f"/memo/{_create(s['lat'], s['lon'], s['radius_km'], site_id)}", status_code=303)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
