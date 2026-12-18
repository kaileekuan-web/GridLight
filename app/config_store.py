"""Versioned grading configuration (thresholds). issues.yaml seeds version 1; experts edit later versions."""
from __future__ import annotations

import copy
import json
from typing import Any

from . import audit, config, db


def _seed() -> dict[str, Any]:
    cfg = copy.deepcopy(config.load_issues_file())
    cfg.pop("x-templates", None)
    return cfg


def active() -> tuple[int, dict[str, Any], dict[str, Any]]:
    """Return (version, config, meta) for the newest version, seeding v1 from issues.yaml if needed."""
    with db.conn() as c:
        row = c.execute("SELECT * FROM config_versions ORDER BY id DESC LIMIT 1").fetchone()
        if row is None:
            c.execute("INSERT INTO config_versions (created_at, author, note, content_json) VALUES (?,?,?,?)",
                      (db.now(), "system", "Seed from issues.yaml (PLACEHOLDER thresholds)", json.dumps(_seed())))
            row = c.execute("SELECT * FROM config_versions ORDER BY id DESC LIMIT 1").fetchone()
    return row["id"], json.loads(row["content_json"]), {k: row[k] for k in ("created_at", "author", "note")}


def versions() -> list[dict[str, Any]]:
    active()
    with db.conn() as c:
        return [dict(r) for r in c.execute("SELECT id, created_at, author, note FROM config_versions ORDER BY id DESC")]


def _num(raw: str, label: str) -> float | None:
    raw = (raw or "").strip()
    if raw == "":
        return None
    try:
        return float(raw)
    except ValueError as exc:
        raise ValueError(f"{label}: '{raw}' is not a number") from exc


def apply_threshold_form(cfg: dict[str, Any], form: dict[str, str]) -> dict[str, Any]:
    """Return a copy of cfg with thresholds replaced from form fields `t|<issue>|<idx>|<field>`.

    Only numeric thresholds change. Raises ValueError on bad input.
    """
    new = copy.deepcopy(cfg)
    for issue in new["issues"]:
        targets = [(f"{issue['id']}|{i}", r) for i, r in enumerate(issue.get("rules", []))]
        if "derived" in issue:
            targets.append((f"{issue['id']}|d", issue["derived"]))
        for key, rule in targets:
            vals = {}
            for field in ("moderate_at", "large_at"):
                name = f"t|{key}|{field}"
                if name in form:
                    vals[field] = _num(form[name], f"{issue['name']} {field}")
            if not vals:
                continue
            m, l = vals.get("moderate_at"), vals.get("large_at")
            if m is not None and l is not None and m > l:
                raise ValueError(f"{issue['name']}: moderate_at ({m:g}) cannot exceed large_at ({l:g})")
            for field, v in vals.items():
                if v is None:
                    rule.pop(field, None)
                else:
                    rule[field] = int(v) if float(v).is_integer() else v
    return new


def save_version(cfg: dict[str, Any], author: str, note: str) -> int:
    if not note.strip():
        raise ValueError("A change note is required.")
    with db.conn() as c:
        cur = c.execute("INSERT INTO config_versions (created_at, author, note, content_json) VALUES (?,?,?,?)",
                        (db.now(), author, note.strip(), json.dumps(cfg)))
        vid = int(cur.lastrowid)
    audit.record(author, "config_version_saved", None, f"v{vid}: {note.strip()}")
    return vid
