"""Auth, review workflow, versioned config, PDF, monitoring, connector fallback. No network."""
import pytest
import yaml
from fastapi.testclient import TestClient

from app import auth, config_store, db, main
from app.connectors import default_connectors
from app.connectors.epa_attains import AttainsConnector
from app.connectors.noaa_efh import EfhConnector
from app.connectors.nps_nrhp import NrhpConnector
from app.connectors.nwi import NwiConnector
from app.models import Evidence
from app.monitoring import diff_memos
from app.review import effective_issues

PW = "correct-horse-battery"


class FakeConnector:
    def __init__(self, name, metrics, summary="s"):
        self.name, self.metrics, self.summary = name, metrics, summary

    def fetch(self, lat, lon, radius_km):
        return [Evidence(source="fake", url="u", retrieved_at="t", summary=self.summary,
                         raw={"metrics": self.metrics}, connector=self.name)]


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("GRIDLIGHT_DB_PATH", str(tmp_path / "t.db"))
    auth._FAILS.clear()
    fakes = {"critical_habitat": FakeConnector("critical_habitat", {"units_in_radius": 0, "site_inside_unit": 0})}
    from app import memo as memo_mod
    monkeypatch.setattr(main, "build_memo", lambda lat, lon, r: memo_mod.build_memo(lat, lon, r, fakes))
    auth.create_user("admin", "Ada Admin", PW, "admin")
    auth.create_user("rev", "Dr. Reviewer", PW, "reviewer")
    return TestClient(main.app, follow_redirects=False), fakes


def login(c, user="rev"):
    r = c.post("/login", data={"username": user, "password": PW, "next": "/"})
    assert r.status_code == 303
    return c


def new_memo(c):
    r = c.post("/run", data={"lat": 40, "lon": -90, "radius_km": 5})
    assert r.status_code == 303
    return int(r.headers["location"].rsplit("/", 1)[1])


# ---- connectors ----
@pytest.mark.parametrize("cls", [NwiConnector, AttainsConnector, NrhpConnector, EfhConnector])
def test_connector_failure_falls_back_to_labeled_demo(monkeypatch, cls):
    def boom(self, *a):
        raise RuntimeError("down")
    monkeypatch.setattr(cls, "_fetch_live", boom)
    (ev,) = cls().fetch(40, -90, 5)
    assert ev.is_demo and "DEMO DATA" in ev.source and "DEMO DATA" in ev.summary and ev.metrics


def test_historic_stub_requires_manual_evidence():
    (ev,) = default_connectors()["historic_stub"].fetch(40, -90, 5)
    assert ev.manual_required and "manual evidence required" in ev.summary.lower()


# ---- auth ----
def test_anonymous_cannot_review_or_administer(env):
    c, _ = env
    mid = new_memo(c)
    for path, data in ((f"/memo/{mid}/approve", {}), (f"/memo/{mid}/comment", {"body": "x"}),
                       (f"/memo/{mid}/override", {"issue_id": "climate_change", "grade": "Large", "reason": "long enough reason"})):
        r = c.post(path, data=data)
        assert r.status_code == 303 and r.headers["location"].startswith("/login"), path
    assert c.get("/admin").status_code == 303
    assert db.get_run(mid)["status"] == "draft"


def test_login_failure_lockout_and_role_gate(env):
    c, _ = env
    assert "Invalid" in c.post("/login", data={"username": "rev", "password": "wrong-password"}).text
    for _ in range(5):
        c.post("/login", data={"username": "rev", "password": "wrong-password"})
    assert "Too many" in c.post("/login", data={"username": "rev", "password": PW}).text
    auth._FAILS.clear()
    login(c, "rev")
    assert c.get("/admin").status_code == 403
    assert c.get("/admin/config").status_code == 403


def test_password_rules_and_hashing():
    assert auth.verify_password("abc", auth.hash_password("abc"))
    assert not auth.verify_password("abd", auth.hash_password("abc"))
    with pytest.raises(ValueError):
        auth.create_user("x", "X", "short", "reviewer")


def test_open_redirect_blocked(env):
    c, _ = env
    r = c.post("/login", data={"username": "rev", "password": PW, "next": "https://evil.example"})
    assert r.headers["location"] == "/"


# ---- review workflow ----
def test_override_comment_approve_lock_and_pdf(env):
    c, _ = env
    mid = new_memo(c)
    page = c.get(f"/memo/{mid}").text
    assert 'class="watermark"' in page and "Not expert-reviewed" in page
    assert "Screening aid. Not a licensing document or legal advice." in page
    pdf = c.get(f"/memo/{mid}/pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF") and "DRAFT" in pdf.headers["content-disposition"]

    login(c)
    bad = dict(issue_id="climate_change", grade="Large", reason="short")
    assert c.post(f"/memo/{mid}/override", data=bad).status_code == 400
    assert c.post(f"/memo/{mid}/override", data=dict(bad, grade="Huge", reason="long enough reason")).status_code == 400
    assert c.post(f"/memo/{mid}/override", data=dict(bad, issue_id="nope", reason="long enough reason")).status_code == 400
    assert c.post(f"/memo/{mid}/override", data=dict(bad, reason="Coastal surge exposure not in FEMA data")).status_code == 303
    assert c.post(f"/memo/{mid}/comment", data={"body": "Check NOAA mapper", "issue_id": "aquatic_esa_msa_operation"}).status_code == 303
    page = c.get(f"/memo/{mid}").text
    assert "Reviewer override:" in page and "Coastal surge exposure" in page and "Check NOAA mapper" in page

    assert c.post(f"/memo/{mid}/approve", data={"comments": "ok"}).status_code == 303
    run = db.get_run(mid)
    assert run["status"] == "approved" and run["reviewer"] == "Dr. Reviewer" and len(run["content_hash"]) == 64
    page = c.get(f"/memo/{mid}").text
    assert 'class="watermark"' not in page and "Approved" in page and run["content_hash"] in page
    assert c.post(f"/memo/{mid}/approve", data={}).status_code == 409
    assert c.post(f"/memo/{mid}/comment", data={"body": "late"}).status_code == 409
    assert c.post(f"/memo/{mid}/override", data=dict(bad, reason="Coastal surge exposure again")).status_code == 409
    pdf = c.get(f"/memo/{mid}/pdf")
    assert pdf.status_code == 200 and "approved" in pdf.headers["content-disposition"]

    actions = [a["action"] for a in main.audit.for_run(mid)]
    assert actions == ["memo_generated", "grade_override", "comment", "approved"]


def test_effective_issue_override_changes_final_not_tool_grade():
    memo = {"next_step_by_grade": {"Small": "Data sufficient", "Large": "Full study"},
            "issues": [{"issue_id": "a", "name": "A", "grade": "Small", "label": "Small", "next_step": "Data sufficient",
                        "min_next_step": "", "cost_delay": {"Large": "flag"}}]}
    (i,) = effective_issues(memo, [{"issue_id": "a", "grade": "Large", "reason": "r", "reviewer": "x"}])
    assert i["grade"] == "Small" and i["final_grade"] == "Large"
    assert i["final_next_step"] == "Full study" and i["final_flag"] == "flag"


# ---- versioned thresholds ----
def test_threshold_edit_creates_version_that_grades_new_memos(env):
    c, fakes = env
    fakes["critical_habitat"] = FakeConnector("critical_habitat", {"units_in_radius": 2, "site_inside_unit": 0})
    m1 = new_memo(c)
    assert db.get_run(m1)["memo"]["config_version"] == 1
    te = lambda mid: next(i for i in db.get_run(mid)["memo"]["issues"] if i["issue_id"] == "te_terrestrial_construction")["grade"]
    assert te(m1) == "Moderate"

    login(c, "admin")
    form = {"note": "Experts: any critical habitat is Large", "t|te_terrestrial_construction|1|moderate_at": "1",
            "t|te_terrestrial_construction|1|large_at": "2"}
    assert c.post("/admin/config", data=form).status_code == 303
    assert config_store.active()[0] == 2
    m2 = new_memo(c)
    assert db.get_run(m2)["memo"]["config_version"] == 2 and te(m2) == "Large"
    assert te(m1) == "Moderate"  # old memo keeps its graded result and version

    r = c.post("/admin/config", data={"note": "bad", "t|te_terrestrial_construction|1|moderate_at": "9",
                                      "t|te_terrestrial_construction|1|large_at": "2"})
    assert "error=" in r.headers["location"] and config_store.active()[0] == 2
    r = c.post("/admin/config", data={"note": " "})
    assert "error=" in r.headers["location"] and config_store.active()[0] == 2


def test_apply_threshold_form_validation_and_empty_clears():
    cfg = yaml.safe_load(open(main.BASE.parent / "issues.yaml"))
    cfg.pop("x-templates")
    with pytest.raises(ValueError):
        config_store.apply_threshold_form(cfg, {"t|climate_change|0|moderate_at": "abc"})
    new = config_store.apply_threshold_form(cfg, {"t|climate_change|0|moderate_at": ""})
    rule = next(i for i in new["issues"] if i["id"] == "climate_change")["rules"][0]
    assert "moderate_at" not in rule and cfg != new


def test_admin_user_management(env):
    c, _ = env
    login(c, "admin")
    assert "error=" in c.post("/admin/users", data={"username": "n", "display_name": "N", "password": "short", "role": "reviewer"}).headers["location"]
    assert c.post("/admin/users", data={"username": "n2", "display_name": "N2", "password": PW, "role": "reviewer"}).headers["location"] == "/admin"
    assert "already exists" in c.post("/admin/users", data={"username": "n2", "display_name": "N2", "password": PW, "role": "reviewer"}).headers["location"].replace("%20", " ")
    uid = next(u["id"] for u in auth.list_users() if u["username"] == "n2")
    c.post(f"/admin/users/{uid}/active", data={"active": 0})
    assert auth.authenticate("n2", PW) is None


# ---- monitoring and validation ----
def test_monitoring_rerun_diff(env):
    c, fakes = env
    mid = new_memo(c)
    assert c.post(f"/memo/{mid}/save-site", data={"name": "Alpha"}).status_code == 303
    fakes["critical_habitat"] = FakeConnector("critical_habitat", {"units_in_radius": 6, "site_inside_unit": 0}, "now six units")
    rr = c.post("/sites/1/rerun")
    page = c.get(rr.headers["location"]).text
    assert "Changes since previous run" in page and "Small → Large" in page and "now six units" in page


def test_rejects_non_us_and_bad_radius(env):
    c, _ = env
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
