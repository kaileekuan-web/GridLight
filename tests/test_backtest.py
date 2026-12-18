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
