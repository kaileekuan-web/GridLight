"""GridLight Site Memo: FastAPI app."""
from __future__ import annotations

import logging
from pathlib import Path
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from . import audit, auth, config, config_store, db, review
from .memo import build_memo
from .monitoring import diff_memos
from .pdf import render_pdf

log = logging.getLogger("gridlight")
BASE = Path(__file__).parent


@asynccontextmanager
async def lifespan(_: FastAPI):  # noqa: ANN201
    auth.seed_admin_from_env()
    config_store.active()
    yield


app = FastAPI(title="GridLight Site Memo", lifespan=lifespan)
app.add_middleware(SessionMiddleware, secret_key=auth.secret_key(), same_site="strict", max_age=8 * 3600, https_only=False)
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
templates = Jinja2Templates(directory=BASE / "templates")

# Coarse US bounding box: all connectors are US-only datasets.
LAT_RANGE, LON_RANGE = (17.0, 72.0), (-180.0, -64.0)


@app.exception_handler(auth.LoginRequired)
async def _login_required(request: Request, exc: auth.LoginRequired) -> RedirectResponse:
    return RedirectResponse(f"/login?next={exc.next_url}", status_code=303)


def render(request: Request, name: str, ctx: dict[str, Any] | None = None) -> Any:
    return templates.TemplateResponse(request, name, {"user": auth.current_user(request), **(ctx or {})})


def _validate(lat: float, lon: float, radius_km: float) -> None:
    max_r = config.load_config()["search"]["max_radius_km"]
    if not (LAT_RANGE[0] <= lat <= LAT_RANGE[1] and LON_RANGE[0] <= lon <= LON_RANGE[1]):
        raise HTTPException(400, "Location is outside the United States; the data sources are US-only.")
    if not (0 < radius_km <= max_r):
        raise HTTPException(400, f"Radius must be between 0 and {max_r} km.")


def _actor(request: Request) -> str:
    u = auth.current_user(request)
    return u["username"] if u else "anonymous"


def _create(request: Request, lat: float, lon: float, radius_km: float, site_id: int | None = None) -> int:
    _validate(lat, lon, radius_km)
    log.info("building memo lat=%s lon=%s r=%s site=%s", lat, lon, radius_km, site_id)
    run_id = db.create_run(build_memo(lat, lon, radius_km), site_id)
    audit.record(_actor(request), "memo_generated", run_id, f"{lat},{lon} r={radius_km}km")
    return run_id


def _safe_next(n: str) -> str:
    return n if n.startswith("/") and not n.startswith("//") else "/"


# ---------------- public pages ----------------
@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> Any:
    return render(request, "index.html", {"search": config.load_config()["search"]})


@app.post("/run")
def run(request: Request, lat: float = Form(...), lon: float = Form(...), radius_km: float = Form(...)) -> RedirectResponse:
    return RedirectResponse(f"/memo/{_create(request, lat, lon, radius_km)}", status_code=303)


# ---------------- auth ----------------
@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request, next: str = "/") -> Any:
    return render(request, "login.html", {"next": _safe_next(next), "error": None})


@app.post("/login")
def login(request: Request, username: str = Form(...), password: str = Form(...), next: str = Form("/")) -> Any:
    try:
        u = auth.authenticate(username, password)
    except HTTPException as exc:
        return render(request, "login.html", {"next": _safe_next(next), "error": exc.detail})
    if u is None:
        audit.record(username.strip().lower() or "?", "login_failed")
        return render(request, "login.html", {"next": _safe_next(next), "error": "Invalid username or password."})
    request.session.clear()
    request.session["uid"] = u["id"]
    audit.record(u["username"], "login")
    return RedirectResponse(_safe_next(next), status_code=303)


@app.post("/logout")
def logout(request: Request) -> RedirectResponse:
    audit.record(_actor(request), "logout")
    request.session.clear()
    return RedirectResponse("/", status_code=303)


# ---------------- memo ----------------
def _memo_context(run_id: int) -> dict[str, Any]:
    r = db.get_run(run_id)
    if r is None:
        raise HTTPException(404, "Memo not found")
    memo = r["memo"]
    overrides, comments = db.list_overrides(run_id), db.list_comments(run_id)
    issues = review.effective_issues(memo, overrides)
    return {"run": r, "memo": memo, "overrides": overrides, "comments": comments, "issues": issues,
            "counts": review.counts(issues), "ev": {e["id"]: e for e in memo["evidence"]},
            "flags": [i for i in issues if i["final_flag"]], "audit": audit.for_run(run_id),
            "grades": review.GRADES}


@app.get("/memo/{run_id}", response_class=HTMLResponse)
def memo_page(request: Request, run_id: int) -> Any:
    ctx = _memo_context(run_id)
    r = ctx["run"]
    prev = db.previous_run(r)
    ctx.update(diff=diff_memos(prev["memo"], r["memo"]) if prev else None, prev=prev,
               site=db.get_site(r["site_id"]) if r["site_id"] else None)
    return render(request, "memo.html", ctx)


@app.get("/memo/{run_id}/pdf")
def memo_pdf(run_id: int) -> Response:
    c = _memo_context(run_id)
    data = render_pdf(c["run"], c["memo"], c["issues"], c["counts"], c["comments"], c["audit"])
    suffix = "approved" if c["run"]["status"] == "approved" else "DRAFT"
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="gridlight-memo-{run_id}-{suffix}.pdf"'})


def _draft_or_409(run_id: int) -> dict[str, Any]:
    r = db.get_run(run_id)
    if r is None:
        raise HTTPException(404, "Memo not found")
    if r["status"] != "draft":
        raise HTTPException(409, "Memo is approved and locked.")
    return r


@app.post("/memo/{run_id}/override")
def override(request: Request, run_id: int, issue_id: str = Form(...), grade: str = Form(...), reason: str = Form(...)) -> RedirectResponse:
    u = auth.require_user(request)
    r = _draft_or_409(run_id)
    if issue_id not in {i["issue_id"] for i in r["memo"]["issues"]}:
        raise HTTPException(400, "Unknown issue.")
    if grade not in review.GRADES:
        raise HTTPException(400, "Grade must be Small, Moderate or Large.")
    if len(reason.strip()) < 10:
        raise HTTPException(400, "A reason of at least 10 characters is required.")
    db.add_override(run_id, issue_id, grade, reason.strip(), u["display_name"])
    audit.record(u["username"], "grade_override", run_id, f"{issue_id} -> {grade}: {reason.strip()}")
    return RedirectResponse(f"/memo/{run_id}#issue-{issue_id}", status_code=303)


@app.post("/memo/{run_id}/comment")
def comment(request: Request, run_id: int, body: str = Form(...), issue_id: str = Form("")) -> RedirectResponse:
    u = auth.require_user(request)
    r = _draft_or_409(run_id)
    if issue_id and issue_id not in {i["issue_id"] for i in r["memo"]["issues"]}:
        raise HTTPException(400, "Unknown issue.")
    if not body.strip():
        raise HTTPException(400, "Comment is empty.")
    db.add_comment(run_id, issue_id, u["display_name"], body.strip())
    audit.record(u["username"], "comment", run_id, f"{issue_id or 'general'}: {body.strip()[:120]}")
    return RedirectResponse(f"/memo/{run_id}#issue-{issue_id}" if issue_id else f"/memo/{run_id}", status_code=303)


@app.post("/memo/{run_id}/approve")
def approve(request: Request, run_id: int, comments: str = Form("")) -> RedirectResponse:
    u = auth.require_user(request)
    r = _draft_or_409(run_id)
    h = review.content_hash(r["memo"], db.list_overrides(run_id), db.list_comments(run_id))
    if not db.approve_run(run_id, u["display_name"], comments.strip(), h):
        raise HTTPException(409, "Memo is already approved.")
    audit.record(u["username"], "approved", run_id, f"hash {h[:16]}…")
    return RedirectResponse(f"/memo/{run_id}", status_code=303)


@app.post("/memo/{run_id}/save-site")
def save_site(request: Request, run_id: int, name: str = Form(...)) -> RedirectResponse:
    r = db.get_run(run_id)
    if r is None:
        raise HTTPException(404, "Memo not found")
    if r["site_id"] is not None:
        raise HTTPException(409, "Already saved.")
    if not name.strip():
        raise HTTPException(400, "Name required.")
    db.save_site(run_id, name.strip())
    audit.record(_actor(request), "site_saved", run_id, name.strip())
    return RedirectResponse(f"/memo/{run_id}", status_code=303)


@app.get("/sites", response_class=HTMLResponse)
def sites(request: Request) -> Any:
    return render(request, "saved_sites.html", {"sites": db.list_sites()})


@app.post("/sites/{site_id}/rerun")
def rerun(request: Request, site_id: int) -> RedirectResponse:
    s = db.get_site(site_id)
    if s is None:
        raise HTTPException(404, "Site not found")
    return RedirectResponse(f"/memo/{_create(request, s['lat'], s['lon'], s['radius_km'], site_id)}", status_code=303)


# ---------------- admin ----------------
@app.get("/admin", response_class=HTMLResponse)
def admin(request: Request) -> Any:
    auth.require_user(request, ("admin",))
    return render(request, "admin.html", {"users": auth.list_users(), "audit": audit.recent(40), "error": request.query_params.get("error")})


@app.post("/admin/users")
def admin_create_user(request: Request, username: str = Form(...), display_name: str = Form(...),
                      password: str = Form(...), role: str = Form(...)) -> RedirectResponse:
    u = auth.require_user(request, ("admin",))
    try:
        auth.create_user(username, display_name, password, role)
    except Exception as exc:  # noqa: BLE001 - surface validation and uniqueness errors
        msg = "Username already exists." if "UNIQUE" in str(exc) else str(exc)
        return RedirectResponse(f"/admin?error={msg}", status_code=303)
    audit.record(u["username"], "user_created", None, f"{username.strip().lower()} ({role})")
    return RedirectResponse("/admin", status_code=303)


@app.post("/admin/users/{user_id}/active")
def admin_toggle_user(request: Request, user_id: int, active: int = Form(...)) -> RedirectResponse:
    u = auth.require_user(request, ("admin",))
    if user_id == u["id"]:
        raise HTTPException(400, "You cannot deactivate yourself.")
    auth.set_active(user_id, bool(active))
    audit.record(u["username"], "user_active_changed", None, f"user {user_id} active={active}")
    return RedirectResponse("/admin", status_code=303)


@app.get("/admin/config", response_class=HTMLResponse)
def admin_config(request: Request) -> Any:
    auth.require_user(request, ("admin",))
    version, cfg, meta = config_store.active()
    return render(request, "admin_config.html", {"version": version, "cfg": cfg, "meta": meta,
                                                 "versions": config_store.versions(), "error": request.query_params.get("error")})


@app.post("/admin/config")
async def admin_config_save(request: Request) -> RedirectResponse:
    u = auth.require_user(request, ("admin",))
    form = {k: str(v) for k, v in (await request.form()).items()}
    _, cfg, _ = config_store.active()
    try:
        new = config_store.apply_threshold_form(cfg, form)
        config_store.save_version(new, u["username"], form.get("note", ""))
    except ValueError as exc:
        return RedirectResponse(f"/admin/config?error={exc}", status_code=303)
    return RedirectResponse("/admin/config", status_code=303)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
