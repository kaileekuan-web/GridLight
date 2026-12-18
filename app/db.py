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
  status TEXT NOT NULL DEFAULT 'draft', reviewer TEXT, approved_at TEXT, comments TEXT,
  config_version INTEGER, content_hash TEXT);
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL UNIQUE, display_name TEXT NOT NULL,
  password_hash TEXT NOT NULL, role TEXT NOT NULL CHECK (role IN ('admin','reviewer')),
  active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS overrides (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id INTEGER NOT NULL REFERENCES runs(id), issue_id TEXT NOT NULL,
  grade TEXT NOT NULL, reason TEXT NOT NULL, reviewer TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS comments (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id INTEGER NOT NULL REFERENCES runs(id), issue_id TEXT,
  author TEXT NOT NULL, body TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL,
  run_id INTEGER, detail TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS config_versions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL, author TEXT NOT NULL,
  note TEXT NOT NULL, content_json TEXT NOT NULL);
"""


def _migrate(c: sqlite3.Connection) -> None:
    """Add columns introduced after the first release to pre-existing databases."""
    cols = {r["name"] for r in c.execute("PRAGMA table_info(runs)")}
    for col, typ in (("config_version", "INTEGER"), ("content_hash", "TEXT")):
        if col not in cols:
            c.execute(f"ALTER TABLE runs ADD COLUMN {col} {typ}")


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
        _migrate(c)
        yield c
        c.commit()
    finally:
        c.close()


def create_run(memo: dict[str, Any], site_id: int | None = None) -> int:
    with conn() as c:
        cur = c.execute("INSERT INTO runs (site_id, created_at, memo_json, config_version) VALUES (?,?,?,?)",
                        (site_id, now(), json.dumps(memo), memo.get("config_version")))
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


def approve_run(run_id: int, reviewer: str, comments: str, content_hash: str) -> bool:
    """Approve a draft memo. Returns False if it was already approved."""
    with conn() as c:
        cur = c.execute("UPDATE runs SET status='approved', reviewer=?, approved_at=?, comments=?, content_hash=? "
                        "WHERE id=? AND status='draft'", (reviewer, now(), comments, content_hash, run_id))
        return cur.rowcount == 1


# ---- review: overrides and comments (only while a memo is a draft; callers enforce) ----
def add_override(run_id: int, issue_id: str, grade: str, reason: str, reviewer: str) -> None:
    with conn() as c:
        c.execute("INSERT INTO overrides (run_id, issue_id, grade, reason, reviewer, created_at) VALUES (?,?,?,?,?,?)",
                  (run_id, issue_id, grade, reason, reviewer, now()))


def list_overrides(run_id: int) -> list[dict[str, Any]]:
    with conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM overrides WHERE run_id=? ORDER BY id", (run_id,))]


def add_comment(run_id: int, issue_id: str | None, author: str, body: str) -> None:
    with conn() as c:
        c.execute("INSERT INTO comments (run_id, issue_id, author, body, created_at) VALUES (?,?,?,?,?)",
                  (run_id, issue_id or None, author, body, now()))


def list_comments(run_id: int) -> list[dict[str, Any]]:
    with conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM comments WHERE run_id=? ORDER BY id", (run_id,))]
