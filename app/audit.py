"""Append-only audit trail."""
from __future__ import annotations

import logging
from typing import Any

from . import db

log = logging.getLogger(__name__)


def record(actor: str, action: str, run_id: int | None = None, detail: str = "") -> None:
    with db.conn() as c:
        c.execute("INSERT INTO audit (ts, actor, action, run_id, detail) VALUES (?,?,?,?,?)",
                  (db.now(), actor, action, run_id, detail))
    log.info("audit %s %s run=%s %s", actor, action, run_id, detail)


def for_run(run_id: int) -> list[dict[str, Any]]:
    with db.conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM audit WHERE run_id=? ORDER BY id", (run_id,))]


def recent(limit: int = 50) -> list[dict[str, Any]]:
    with db.conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,))]
