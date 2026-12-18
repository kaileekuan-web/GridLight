"""SQLite persistence: saved sites and memo runs (with review state)."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS sites (
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
  lat REAL NOT NULL, lon REAL NOT NULL, radius_km REAL NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, site_id INTEGER REFERENCES sites(id),
  created_at TEXT NOT NULL, memo_json TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'draft', reviewer TEXT, approved_at TEXT, comments TEXT);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def conn() -> Iterator[sqlite3.Connection]:
    path = config.db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(path)
    c.row_factory = sqlite3.Row
    try:
        c.executescript(SCHEMA)
        yield c
        c.commit()
    finally:
        c.close()


def create_run(memo: dict[str, Any], site_id: int | None = None) -> int:
    with conn() as c:
        cur = c.execute("INSERT INTO runs (site_id, created_at, memo_json) VALUES (?,?,?)",
                        (site_id, now(), json.dumps(memo)))
        return int(cur.lastrowid)


def get_run(run_id: int) -> dict[str, Any] | None:
    with conn() as c:
        row = c.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
    if row is None:
        return None
    d = dict(row)
    d["memo"] = json.loads(d.pop("memo_json"))
    return d


def previous_run(run: dict[str, Any]) -> dict[str, Any] | None:
    if run["site_id"] is None:
        return None
    with conn() as c:
        row = c.execute("SELECT id FROM runs WHERE site_id=? AND id<? ORDER BY id DESC LIMIT 1",
                        (run["site_id"], run["id"])).fetchone()
    return get_run(row["id"]) if row else None


def save_site(run_id: int, name: str) -> int:
    run = get_run(run_id)
    assert run is not None
    s = run["memo"]["site"]
    with conn() as c:
        cur = c.execute("INSERT INTO sites (name, lat, lon, radius_km, created_at) VALUES (?,?,?,?,?)",
                        (name, s["lat"], s["lon"], s["radius_km"], now()))
        site_id = int(cur.lastrowid)
        c.execute("UPDATE runs SET site_id=? WHERE id=?", (site_id, run_id))
    return site_id


def list_sites() -> list[dict[str, Any]]:
    with conn() as c:
        rows = c.execute(
            "SELECT s.*, (SELECT COUNT(*) FROM runs r WHERE r.site_id=s.id) AS n_runs, "
            "(SELECT MAX(id) FROM runs r WHERE r.site_id=s.id) AS last_run FROM sites s ORDER BY s.id DESC").fetchall()
    return [dict(r) for r in rows]


def get_site(site_id: int) -> dict[str, Any] | None:
    with conn() as c:
        row = c.execute("SELECT * FROM sites WHERE id=?", (site_id,)).fetchone()
    return dict(row) if row else None


def approve_run(run_id: int, reviewer: str, comments: str) -> bool:
    """Approve a draft memo. Returns False if it was already approved."""
    with conn() as c:
        cur = c.execute("UPDATE runs SET status='approved', reviewer=?, approved_at=?, comments=? "
                        "WHERE id=? AND status='draft'", (reviewer, now(), comments, run_id))
        return cur.rowcount == 1
