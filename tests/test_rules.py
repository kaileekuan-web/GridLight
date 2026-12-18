"""Grading-rule tests against the 17 NUREG-2249 Category 2 issues. Fixtures only; no network."""
import json
from pathlib import Path

import pytest
import yaml

from app.models import Evidence
from app.rules import NOT_ASSESSED, grade_all, grade_issue, raise_to_floor

ROOT = Path(__file__).resolve().parent.parent
CFG = yaml.safe_load((ROOT / "issues.yaml").read_text())
FX = json.loads((Path(__file__).parent / "fixtures" / "evidence.json").read_text())
APPLICANT = {"purpose_and_need", "need_for_power", "site_alternatives", "energy_alternatives", "system_design_alternatives"}
NO_DATA = APPLICANT | {"aquatic_thermal_ops", "aquatic_cooling_discharge_ops", "decommissioning"}


def ev(name: str) -> list[Evidence]:
    return [Evidence.from_dict(d) for d in FX[name]]


def graded(name: str) -> dict:
    return {r.issue_id: r for r in grade_all(CFG, ev(name))}


def test_seventeen_nuregs_issues_with_sections():
    assert len(CFG["issues"]) == 17
    assert all(i.get("nrc_section") for i in CFG["issues"])
    text = (ROOT / "issues.yaml").read_text()
    assert "NUREG-2249" in text and "PLACEHOLDER" in text


def test_no_evidence_is_never_graded():
    for res in grade_all(CFG, []):
        assert res.grade is None and res.label == NOT_ASSESSED and res.evidence_ids == []
        assert res.next_step == CFG["not_assessed_next_step"]


@pytest.mark.parametrize("scenario", list(FX))
def test_issues_without_public_data_are_never_graded(scenario):
    r = graded(scenario)
    for iid in NO_DATA:
        assert r[iid].grade is None and r[iid].label == NOT_ASSESSED, iid
        assert r[iid].data_gaps
    for iid in APPLICANT:
        assert r[iid].applicant_provided


def test_historic_graded_from_nrhp_but_manual_gap_and_floor_remain():
    r = graded("all_small")["historic_construction"]
    assert r.grade == "Small"
    assert any("manual evidence required" in g for g in r.data_gaps)
    assert r.next_step == "Fill data gap"  # floor: Section 106 consultation is always needed


def test_small_species_issue_still_needs_ipac_step():
    r = graded("all_small")["te_terrestrial_construction"]
    assert r.grade == "Small" and r.next_step == "Fill data gap"
    assert r.cost_delay_flag == ""


def test_all_small_scenario():
    r = graded("all_small")
    for iid in ("surface_water_quality_ops", "te_terrestrial_operation", "aquatic_esa_msa_construction",
                "aquatic_esa_msa_operation", "historic_operation", "climate_change"):
        assert r[iid].grade == "Small", iid
    assert r["cumulative_impacts"].grade == "Small"


def test_highest_rule_wins_and_large_next_step():
    r = graded("coastal_inside_ch")
    assert r["te_terrestrial_construction"].grade == "Large"
    assert r["te_terrestrial_construction"].next_step == "Full study"
    assert r["te_terrestrial_construction"].cost_delay_flag
    assert r["aquatic_esa_msa_operation"].grade == "Large"
    assert r["surface_water_quality_ops"].grade == "Large"
    assert r["climate_change"].grade == "Large"
    assert r["historic_operation"].grade == "Large"  # 2 NHLs and 12 listed


def test_every_grade_lists_its_evidence():
    for scenario in FX:
        for res in grade_all(CFG, ev(scenario)):
            if res.grade is not None:
                assert res.evidence_ids, f"{scenario}/{res.issue_id} graded without evidence"
                assert res.triggers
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
        e.is_demo = e.connector == "epa_attains"
    r = {x.issue_id: x for x in grade_all(CFG, evs)}
    assert r["surface_water_quality_ops"].uses_demo is True
    assert r["te_terrestrial_construction"].uses_demo is False


def test_wrong_connector_metrics_do_not_grade():
    only_fema = [Evidence(source="s", url="u", retrieved_at="t", summary="", connector="fema_nfhl", id="E1",
                          raw={"metrics": {"site_in_sfha": 1}})]
    r = {x.issue_id: x for x in grade_all(CFG, only_fema)}
    assert r["surface_water_quality_ops"].grade is None
    assert r["climate_change"].grade == "Moderate"


def test_cumulative_counts_other_issues():
    assert graded("coastal_inside_ch")["cumulative_impacts"].grade == "Large"
    assert graded("all_small")["cumulative_impacts"].grade == "Small"


def test_raise_to_floor():
    assert raise_to_floor("Data sufficient", "Fill data gap") == "Fill data gap"
    assert raise_to_floor("Full study", "Fill data gap") == "Full study"
    assert raise_to_floor("Data sufficient", "") == "Data sufficient"
