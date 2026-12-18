"""Combine tool grades with reviewer overrides; integrity hash for approvals."""
from __future__ import annotations

import hashlib
import json
from typing import Any

from .rules import NOT_ASSESSED, raise_to_floor

GRADES = ("Small", "Moderate", "Large")


def effective_issues(memo: dict[str, Any], overrides: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each issue dict plus: override (latest, or None), final_grade, final_label, final_next_step, final_flag."""
    latest = {o["issue_id"]: o for o in overrides}  # ordered by id, so later rows win
    steps = memo.get("next_step_by_grade", {})
    out = []
    for i in memo["issues"]:
        o = latest.get(i["issue_id"])
        grade = o["grade"] if o else i["grade"]
        d = dict(i, override=o, final_grade=grade, final_label=grade or NOT_ASSESSED)
        if o:
            d["final_next_step"] = raise_to_floor(steps.get(grade, i["next_step"]), i.get("min_next_step", ""))
        else:
            d["final_next_step"] = i["next_step"]
        d["final_flag"] = (i.get("cost_delay") or {}).get(grade, "") if grade else ""
        out.append(d)
    return out


def counts(issues: list[dict[str, Any]]) -> dict[str, int]:
    c = {g: sum(1 for i in issues if i["final_grade"] == g) for g in GRADES}
    c["Not assessed"] = sum(1 for i in issues if i["final_grade"] is None)
    return c


def content_hash(memo: dict[str, Any], overrides: list[dict[str, Any]], comments: list[dict[str, Any]]) -> str:
    blob = json.dumps({"memo": memo, "overrides": overrides, "comments": comments}, sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()
