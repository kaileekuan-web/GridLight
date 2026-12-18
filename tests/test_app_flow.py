"""Monitoring diff, connector fallback, review workflow. No network."""
from fastapi.testclient import TestClient

from app import db, main
from app.connectors import default_connectors
from app.connectors.nwi import NwiConnector
from app.models import Evidence
from app.monitoring import diff_memos


class FakeConnector:
    def __init__(self, name, metrics, summary="s"):
        self.name, self.metrics, self.summary = name, metrics, summary

    def fetch(self, lat, lon, radius_km):
        return [Evidence(source="fake", url="u", retrieved_at="t", summary=self.summary,
                         raw={"metrics": self.metrics}, connector=self.name)]


def test_connector_failure_falls_back_to_labeled_demo(monkeypatch):
    def boom(self, *a):
        raise RuntimeError("down")
    monkeypatch.setattr(NwiConnector, "_fetch_live", boom)
    (ev,) = NwiConnector().fetch(40, -90, 5)
    assert ev.is_demo and "DEMO DATA" in ev.source and "DEMO DATA" in ev.summary


def test_historic_stub_requires_manual_evidence():
    (ev,) = default_connectors()["historic_stub"].fetch(40, -90, 5)
    assert ev.manual_required and "manual evidence required" in ev.summary.lower()


def _client(monkeypatch, tmp_path, fakes):
    monkeypatch.setenv("GRIDLIGHT_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setattr(main, "build_memo", lambda lat, lon, r: __import__("app.memo", fromlist=["x"]).build_memo(lat, lon, r, fakes))
    return TestClient(main.app, follow_redirects=False)


def test_review_workflow_and_monitoring(monkeypatch, tmp_path):
    fakes = {"critical_habitat": FakeConnector("critical_habitat", {"units_in_radius": 0, "site_inside_unit": 0})}
    c = _client(monkeypatch, tmp_path, fakes)
    r = c.post("/run", data={"lat": 40, "lon": -90, "radius_km": 5})
    assert r.status_code == 303
    page = c.get(r.headers["location"]).text
    assert "DRAFT" in page and "Not expert-reviewed" in page and 'class="watermark"' in page
    assert "Screening aid. Not a licensing document or legal advice." in page
    assert c.post("/memo/1/approve", data={"reviewer": " ", "comments": ""}).status_code == 400
    assert c.post("/memo/1/approve", data={"reviewer": "Dr. Test", "comments": "ok"}).status_code == 303
    page = c.get("/memo/1").text
    assert 'class="watermark"' not in page and "Dr. Test" in page and "Approved" in page
    assert c.post("/memo/1/approve", data={"reviewer": "x"}).status_code == 409

    # monitoring: save, change data, re-run, diff
    assert c.post("/memo/1/save-site", data={"name": "Alpha"}).status_code == 303
    fakes["critical_habitat"] = FakeConnector("critical_habitat", {"units_in_radius": 6, "site_inside_unit": 0}, "now six units")
    rr = c.post("/sites/1/rerun")
    page = c.get(rr.headers["location"]).text
    assert "Changes since previous run" in page and "Small → Large" in page and "now six units" in page


def test_rejects_non_us_and_bad_radius(monkeypatch, tmp_path):
    c = _client(monkeypatch, tmp_path, {})
    assert c.post("/run", data={"lat": 51.5, "lon": 0.0, "radius_km": 5}).status_code == 400
    assert c.post("/run", data={"lat": 40, "lon": -90, "radius_km": 500}).status_code == 400


def test_diff_detects_changed_grade_and_new_evidence():
    def memo(label, summ):
        return {"evidence": [{"key": summ, "id": "E1", "source": "s", "summary": summ}],
                "issues": [{"issue_id": "a", "name": "A", "label": label}]}
    d = diff_memos(memo("Small", "x"), memo("Large", "y"))
    assert d["changed_grades"] == [{"issue": "A", "from": "Small", "to": "Large"}]
    assert len(d["new_evidence"]) == 1 and len(d["removed_evidence"]) == 1
    assert not diff_memos(memo("Small", "x"), memo("Small", "x"))["has_changes"]
