"""Grading-rule tests. Fixtures only; no network."""
import json
from pathlib import Path

import pytest
import yaml

from app.models import Evidence
from app.rules import NOT_ASSESSED, grade_all, grade_issue

ROOT = Path(__file__).resolve().parent.parent
CFG = yaml.safe_load((ROOT / "issues.yaml").read_text())
FX = json.loads((Path(__file__).parent / "fixtures" / "evidence.json").read_text())


def ev(name: str) -> list[Evidence]:
    return [Evidence.from_dict(d) for d in FX[name]]


def by_id(results):
    return {r.issue_id: r for r in results}


def issue(issue_id: str) -> dict:
    return next(i for i in CFG["issues"] if i["id"] == issue_id)


def test_no_evidence_is_never_graded():
    r = by_id(grade_all(CFG, []))
    for res in r.values():
        assert res.grade is None
        assert res.label == NOT_ASSESSED
        assert res.evidence_ids == []
        assert res.next_step == CFG["not_assessed_next_step"]


def test_manual_only_evidence_is_data_gap():
    r = by_id(grade_all(CFG, ev("all_small")))["historic_cultural"]
    assert r.grade is None and r.label == NOT_ASSESSED
    assert any("manual evidence required" in g for g in r.data_gaps)
    assert r.evidence_ids == []


def test_all_small_scenario():
    r = by_id(grade_all(CFG, ev("all_small")))
    for iid in ("te_species_habitat", "essential_fish_habitat", "surface_water_quality", "climate_change"):
        assert r[iid].grade == "Small", iid
        assert r[iid].next_step == "Data sufficient"
        assert r[iid].cost_delay_flag == ""
    # historic is a gap, so cumulative has 4 graded issues, none Moderate+
    assert r["cumulative_impacts"].grade == "Small"


def test_highest_rule_wins_and_large_next_step():
    r = by_id(grade_all(CFG, ev("coastal_inside_ch")))
    te = r["te_species_habitat"]
    assert te.grade == "Large" and te.next_step == "Full study"
    assert te.cost_delay_flag
    assert r["climate_change"].grade == "Large"  # coastal V zone rule


def test_every_grade_lists_its_evidence():
    for scenario in FX:
        for res in grade_all(CFG, ev(scenario)):
            if res.grade is not None:
                assert res.evidence_ids, f"{scenario}/{res.issue_id} graded without evidence"
            assert (res.grade is None) == (res.label == NOT_ASSESSED)


@pytest.mark.parametrize("value,expected", [(0, "Small"), (1, "Moderate"), (4, "Moderate"), (5, "Large")])
def test_threshold_boundaries(value, expected):
    iss = {"id": "x", "name": "x", "connectors": ["critical_habitat"],
           "rules": [{"metric": "critical_habitat.units_in_radius", "moderate_at": 1, "large_at": 5}]}
    e = Evidence(source="s", url="u", retrieved_at="t", summary="s", connector="critical_habitat", id="E1",
                 raw={"metrics": {"units_in_radius": value}})
    assert grade_issue(iss, [e], CFG).grade == expected


def test_demo_evidence_is_flagged_on_the_grade():
    evs = ev("all_small")
    for e in evs:
        e.is_demo = e.connector == "nwi"
    r = by_id(grade_all(CFG, evs))
    assert r["essential_fish_habitat"].uses_demo is True
    assert r["te_species_habitat"].uses_demo is False


def test_missing_metric_reports_gap_but_other_rules_still_grade():
    evs = [e for e in ev("all_small") if e.connector == "nwi"]
    res = by_id(grade_all(CFG, evs))["surface_water_quality"]
    assert res.grade == "Small"
    res2 = by_id(grade_all(CFG, [Evidence(source="s", url="u", retrieved_at="t", summary="", connector="fema_nfhl", id="E1",
                                          raw={"metrics": {"site_in_sfha": 1}})]))["surface_water_quality"]
    assert res2.grade is None  # fema metrics aren't used by this issue's rules


def test_cumulative_counts_other_issues():
    r = by_id(grade_all(CFG, ev("coastal_inside_ch")))
    assert r["cumulative_impacts"].grade == "Large"  # 4 graded issues at Moderate+


def test_issues_yaml_contract():
    text = (ROOT / "issues.yaml").read_text()
    assert "PLACEHOLDER" in text and "NUREG-2249" in text and "TODO" in text
    assert len(CFG["issues"]) == 6
    for i in CFG["issues"]:
        assert {"id", "name", "connectors", "evidence_needed", "expert_notes"} <= set(i)
