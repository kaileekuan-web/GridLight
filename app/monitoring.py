"""What changed between two runs of the same site."""
from __future__ import annotations

from typing import Any


def diff_memos(prev: dict[str, Any], curr: dict[str, Any]) -> dict[str, Any]:
    pk = {e["key"]: e for e in prev["evidence"]}
    ck = {e["key"]: e for e in curr["evidence"]}
    prev_issues = {i["issue_id"]: i for i in prev["issues"]}
    changed = []
    for i in curr["issues"]:
        old = prev_issues.get(i["issue_id"])
        if old is None:
            changed.append({"issue": i["name"], "from": "(absent)", "to": i["label"]})
        elif old["label"] != i["label"]:
            changed.append({"issue": i["name"], "from": old["label"], "to": i["label"]})
    new_ev = [ck[k] for k in ck if k not in pk]
    gone_ev = [pk[k] for k in pk if k not in ck]
    # manual stub evidence carries a fresh timestamp but identical text, so it never shows as new
    return {
        "new_evidence": [{"id": e["id"], "source": e["source"], "summary": e["summary"]} for e in new_ev],
        "removed_evidence": [{"source": e["source"], "summary": e["summary"]} for e in gone_ev],
        "changed_grades": changed,
        "has_changes": bool(new_ev or gone_ev or changed),
    }
