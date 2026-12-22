from backtest.run_backtest import compare


def test_compare_excludes_not_assessed_from_rate():
    rows = [
        {"site_name": "S", "issue_id": "a", "nrc_finding": "Small", "source": "x"},
        {"site_name": "S", "issue_id": "b", "nrc_finding": "Large", "source": "x"},
        {"site_name": "S", "issue_id": "c", "nrc_finding": "Moderate", "source": "x"},
    ]
    out = compare(rows, {("S", "a"): "Small", ("S", "b"): "Small", ("S", "c"): None})
    assert (out["compared"], out["agree"], out["not_assessed"], out["rate"]) == (2, 1, 1, 0.5)


def test_compare_empty_has_no_rate():
    assert compare([], {})["rate"] is None


import csv

from backtest import run_backtest
from backtest.run_backtest import REQUIRED, load_key


def _key(tmp_path, nrc="Moderate"):
    p = tmp_path / "key.csv"
    p.write_text("site_name,lat,lon,radius_km,issue_id,nrc_finding,source\n"
                 f"S,40,-90,5,a,{nrc},doc\n")
    return p


def _memo(uses_demo, grade="Moderate"):
    return lambda lat, lon, rad: {"uses_demo": uses_demo, "issues": [{"issue_id": "a", "grade": grade}]}


def test_main_fails_nonzero_on_demo_data(tmp_path, capsys):
    assert run_backtest.main(["x", str(_key(tmp_path))], memo_fn=_memo(True)) != 0
    out = capsys.readouterr()
    assert "DEMO DATA" in out.err and "Exact agreement" not in out.out


def test_main_passes_with_live_data(tmp_path):
    assert run_backtest.main(["x", str(_key(tmp_path))], memo_fn=_memo(False)) == 0


def test_recall_over_non_small_rows_with_counts():
    rows = [{"site_name": "S", "issue_id": i, "nrc_finding": f, "source": "x"}
            for i, f in [("a", "Small"), ("b", "Large"), ("c", "Moderate"), ("d", "Large"), ("e", "Moderate")]]
    grades = {("S", "a"): "Large", ("S", "b"): "Moderate", ("S", "c"): "Small", ("S", "d"): None, ("S", "e"): "Moderate"}
    out = compare(rows, grades)
    # non-Small assessed: b (caught), c (missed), e (caught); d not assessed
    assert (out["nonsmall_compared"], out["nonsmall_caught"], out["nonsmall_not_assessed"]) == (3, 2, 1)
    assert out["recall"] == 2 / 3
    assert (out["compared"], out["agree"]) == (4, 1)  # exact agreement unchanged and reported alongside


def test_recall_none_when_no_non_small_rows():
    out = compare([{"site_name": "S", "issue_id": "a", "nrc_finding": "Small", "source": "x"}], {("S", "a"): "Small"})
    assert out["recall"] is None and out["nonsmall_compared"] == 0


def test_main_prints_recall_counts(tmp_path, capsys):
    run_backtest.main(["x", str(_key(tmp_path))], memo_fn=_memo(False))
    assert "Recall on non-Small NRC findings: 1/1" in capsys.readouterr().out


def test_template_has_new_columns_and_required_still_load(tmp_path):
    cols = next(csv.reader(open(run_backtest.HERE / "answer_key_template.csv")))
    assert cols[-4:] == ["page", "driver", "crosswalk_note", "grader"]
    assert set(REQUIRED) <= set(cols)
    assert load_key(_key(tmp_path))  # old-format keys without the new columns still load


def test_strict_recall_and_coverage_count_not_assessed_as_misses():
    rows = [{"site_name": "S", "issue_id": i, "nrc_finding": f, "source": "x"}
            for i, f in [("a", "Small"), ("b", "Large"), ("c", "Moderate"), ("d", "Large"), ("e", "Moderate")]]
    grades = {("S", "a"): "Large", ("S", "b"): "Moderate", ("S", "c"): "Small", ("S", "d"): None, ("S", "e"): "Moderate"}
    out = compare(rows, grades)
    assert out["nonsmall_total"] == 4  # b, c, d, e (Small row excluded)
    assert out["strict_recall"] == 2 / 4  # d (not assessed) counts as a miss
    assert out["coverage"] == 3 / 4
    assert out["recall"] == 2 / 3  # unchanged


def test_strict_recall_and_coverage_none_without_non_small_rows():
    out = compare([{"site_name": "S", "issue_id": "a", "nrc_finding": "Small", "source": "x"}], {("S", "a"): "Small"})
    assert out["strict_recall"] is None and out["coverage"] is None


def test_main_prints_strict_recall_and_coverage_with_counts(tmp_path, capsys):
    p = tmp_path / "key.csv"
    p.write_text("site_name,lat,lon,radius_km,issue_id,nrc_finding,source\n"
                 "S,40,-90,5,a,Moderate,doc\nS,40,-90,5,b,Large,doc\n")
    memo = lambda lat, lon, rad: {"uses_demo": False, "issues": [{"issue_id": "a", "grade": "Moderate"},
                                                                {"issue_id": "b", "grade": None}]}
    run_backtest.main(["x", str(p)], memo_fn=memo)
    out = capsys.readouterr().out
    assert "Recall on non-Small NRC findings: 1/1 (100.0%)" in out
    assert "Strict recall (not assessed = miss): 1/2 (50.0%)" in out
    assert "Coverage on non-Small NRC findings: 1/2 (50.0%)" in out
