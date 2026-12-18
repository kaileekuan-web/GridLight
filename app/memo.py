"""Assemble a memo: run connectors -> number evidence -> grade -> data gaps."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

from . import config_store
from .connectors import Connector, default_connectors
from .models import Evidence
from .rules import grade_all

log = logging.getLogger(__name__)

DISCLAIMER = "Screening aid. Not a licensing document or legal advice."


def build_memo(lat: float, lon: float, radius_km: float,
               connectors: dict[str, Connector] | None = None,
               cfg: dict[str, Any] | None = None, config_version: int | None = None) -> dict[str, Any]:
    cons = connectors if connectors is not None else default_connectors()
    with ThreadPoolExecutor(max_workers=len(cons) or 1) as pool:
        batches = list(pool.map(lambda c: c.fetch(lat, lon, radius_km), cons.values()))
    evidence: list[Evidence] = [e for batch in batches for e in batch]
    for i, e in enumerate(evidence, 1):
        e.id = f"E{i}"

    if cfg is None:
        config_version, cfg, _ = config_store.active()
    issues = grade_all(cfg, evidence)
    for issue_cfg, res in zip(cfg["issues"], issues):
        wanted = set(issue_cfg.get("connectors", []))
        res.related_evidence_ids = [e.id for e in evidence if e.connector in wanted]

    gaps: list[str] = []
    n_applicant = sum(1 for r in issues if r.applicant_provided)
    if n_applicant:
        gaps.append(f"{n_applicant} non-resource issues (e.g. purpose and need, alternatives) must come from the applicant's environmental report")
    for e in evidence:
        if e.is_demo:
            gaps.append(f"{e.connector}: live data unavailable, DEMO DATA shown ({e.raw.get('live_error', 'unknown error')})")
        if e.manual_required:
            gaps.append(f"{e.source}: manual evidence required")
    for r in issues:
        if r.grade is None and not r.applicant_provided:
            gaps.append(f"{r.name}: {r.label}")
    flags = [{"issue": r.name, "grade": r.grade, "flag": r.cost_delay_flag, "next_step": r.next_step}
             for r in issues if r.cost_delay_flag]

    counts = {k: sum(1 for r in issues if r.label == k) for k in ("Small", "Moderate", "Large")}
    counts["Not assessed"] = sum(1 for r in issues if r.grade is None)
    return {
        "site": {"lat": lat, "lon": lon, "radius_km": radius_km},
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "evidence": [e.to_dict() for e in evidence],
        "issues": [r.to_dict() for r in issues],
        "data_gaps": gaps,
        "cost_delay_flags": flags,
        "counts": counts,
        "uses_demo": any(e.is_demo for e in evidence),
        "config_version": config_version,
        "next_step_by_grade": cfg["next_step_by_grade"],
        "disclaimer": DISCLAIMER,
    }
