"""Transparent rules engine: evidence + issues.yaml thresholds -> grades.

No I/O here. Pure functions, so it is fully testable with fixtures.
"""
from __future__ import annotations

from typing import Any

from .models import Evidence, IssueResult

LEVELS = ["Small", "Moderate", "Large"]
NOT_ASSESSED = "Not assessed: data gap"
STEP_ORDER = ["Data sufficient", "Fill data gap", "Full study"]


def raise_to_floor(step: str, floor: str) -> str:
    """Never report a step lower than `floor` (data covers only part of the issue)."""
    if floor in STEP_ORDER and step in STEP_ORDER and STEP_ORDER.index(step) < STEP_ORDER.index(floor):
        return floor
    return step


def _level_for(value: float, rule: dict[str, Any]) -> int:
    large, moderate = rule.get("large_at"), rule.get("moderate_at")
    if large is not None and value >= large:
        return 2
    if moderate is not None and value >= moderate:
        return 1
    return 0


def _usable(ev: Evidence) -> bool:
    return not ev.manual_required


def _finish(issue: dict[str, Any], cfg: dict[str, Any], level: int | None, ev_ids: list[str],
            triggers: list[str], gaps: list[str], demo: bool) -> IssueResult:
    if level is None:
        grade, label, step, flag = None, NOT_ASSESSED, cfg["not_assessed_next_step"], ""
        ev_ids = []  # an ungraded issue claims no supporting evidence
    else:
        grade = LEVELS[level]
        label = grade
        step = raise_to_floor(cfg["next_step_by_grade"][grade], issue.get("min_next_step", ""))
        flag = (issue.get("cost_delay") or {}).get(grade, "")
    return IssueResult(
        issue_id=issue["id"], name=issue["name"], grade=grade, label=label, next_step=step,
        evidence_ids=sorted(set(ev_ids), key=lambda s: int(s[1:]) if s[1:].isdigit() else 0),
        triggers=triggers, data_gaps=gaps, uses_demo=demo,
        evidence_needed=list(issue.get("evidence_needed", [])),
        expert_notes=str(issue.get("expert_notes", "")).strip(), cost_delay_flag=flag,
        nrc_section=str(issue.get("nrc_section", "")), phase=str(issue.get("phase", "")),
        applicant_provided=bool(issue.get("applicant_provided")), min_next_step=issue.get("min_next_step", ""),
        cost_delay=dict(issue.get("cost_delay") or {}),
    )


def grade_issue(issue: dict[str, Any], evidence: list[Evidence], cfg: dict[str, Any]) -> IssueResult:
    """Grade a connector-based issue. `cfg` is the parsed issues.yaml top level."""
    wanted = set(issue.get("connectors", []))
    relevant = [e for e in evidence if e.connector in wanted]
    best: int | None = None
    ev_ids: list[str] = []
    triggers: list[str] = []
    gaps: list[str] = []
    demo = False

    if issue.get("applicant_provided"):
        gaps.append("Applicant-provided: must be described in the applicant's environmental report; no public data source")
    elif not issue.get("rules"):
        gaps.append("No automated rule or data source for this issue; expert evidence required")
    for e in relevant:
        if e.manual_required:
            gaps.append(f"{e.source}: manual evidence required")

    for rule in issue.get("rules", []):
        conn, _, name = rule["metric"].partition(".")
        sources = [e for e in relevant if e.connector == conn and _usable(e) and name in e.metrics]
        if not sources:
            gaps.append(f"No value for metric {rule['metric']} (connector returned no usable data)")
            continue
        for e in sources:
            value = e.metrics[name]
            lvl = _level_for(value, rule)
            best = lvl if best is None else max(best, lvl)
            ev_ids.append(e.id)
            demo = demo or e.is_demo
            thr = ", ".join(f"{k}={rule[k]}" for k in ("moderate_at", "large_at") if rule.get(k) is not None)
            triggers.append(f"{rule['metric']} = {value:g} [{thr}] -> {LEVELS[lvl]} (evidence {e.id}{', DEMO DATA' if e.is_demo else ''})")
    return _finish(issue, cfg, best, ev_ids, triggers, gaps, demo)


def grade_derived(issue: dict[str, Any], others: list[IssueResult], cfg: dict[str, Any]) -> IssueResult:
    d = issue["derived"]
    floor = LEVELS.index(d["count_issues_at_least"])
    graded = [r for r in others if r.grade is not None]
    if not graded:
        return _finish(issue, cfg, None, [], [], ["No other issue could be graded"], False)
    hits = [r for r in graded if LEVELS.index(r.grade) >= floor]
    level = _level_for(len(hits), d)
    ev_ids = [i for r in graded for i in r.evidence_ids]
    trig = [f"{len(hits)} of {len(graded)} graded issues are {d['count_issues_at_least']} or higher "
            f"[moderate_at={d.get('moderate_at')}, large_at={d.get('large_at')}] -> {LEVELS[level]}"]
    trig += [f"  contributes: {r.name} = {r.grade}" for r in hits]
    gaps = [f"{r.name}: not assessed" for r in others if r.grade is None and not r.applicant_provided]
    return _finish(issue, cfg, level, ev_ids, trig, gaps, any(r.uses_demo for r in graded))


def grade_all(cfg: dict[str, Any], evidence: list[Evidence]) -> list[IssueResult]:
    results: dict[str, IssueResult] = {}
    for issue in cfg["issues"]:
        if "derived" not in issue:
            results[issue["id"]] = grade_issue(issue, evidence, cfg)
    for issue in cfg["issues"]:
        if "derived" in issue:
            results[issue["id"]] = grade_derived(issue, [r for r in results.values()], cfg)
    return [results[i["id"]] for i in cfg["issues"]]
