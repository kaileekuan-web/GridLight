"""Compare GridLight grades to an NRC answer key and report the agreement rate.

Usage:  python -m backtest.run_backtest [path/to/answer_key.csv]
Default input: backtest/answer_key.csv (copy answer_key_template.csv and fill it in).
No data ships with this repo; nothing here is a result.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path
from typing import Any

from app import config
from app.memo import build_memo

HERE = Path(__file__).parent
VALID = {"small": "Small", "moderate": "Moderate", "large": "Large"}
REQUIRED = ["site_name", "lat", "lon", "radius_km", "issue_id", "nrc_finding", "source"]


def load_key(path: Path) -> list[dict[str, str]]:
    with path.open(newline="") as f:
        reader = csv.DictReader(f)
        missing = [c for c in REQUIRED if c not in (reader.fieldnames or [])]
        if missing:
            raise SystemExit(f"{path} is missing columns: {missing}")
        return [r for r in reader if any((v or "").strip() for v in r.values())]


def compare(rows: list[dict[str, str]], grades: dict[tuple[str, str], str | None]) -> dict[str, Any]:
    """grades maps (site_name, issue_id) -> our grade or None (not assessed)."""
    compared = agree = not_assessed = 0
    details = []
    for r in rows:
        key = (r["site_name"], r["issue_id"])
        nrc = VALID.get(r["nrc_finding"].strip().lower())
        ours = grades.get(key)
        if nrc is None:
            details.append({**r, "ours": ours, "result": "skipped (unrecognised NRC finding)"})
        elif ours is None:
            not_assessed += 1
            details.append({**r, "ours": None, "result": "not assessed"})
        else:
            compared += 1
            ok = ours == nrc
            agree += ok
            details.append({**r, "ours": ours, "result": "agree" if ok else "DISAGREE"})
    return {"compared": compared, "agree": agree, "not_assessed": not_assessed,
            "rate": (agree / compared) if compared else None, "details": details}


def main(argv: list[str]) -> int:
    path = Path(argv[1]) if len(argv) > 1 else HERE / "answer_key.csv"
    if not path.exists():
        print(f"No answer key at {path}.\nCopy backtest/answer_key_template.csv to backtest/answer_key.csv and fill it in.\nSee backtest/README.md.")
        return 0
    rows = load_key(path)
    if not rows:
        print("Answer key has no data rows. Nothing to compare (no results are fabricated). See backtest/README.md.")
        return 0
    sites = {(r["site_name"], float(r["lat"]), float(r["lon"]), float(r["radius_km"])) for r in rows}
    grades: dict[tuple[str, str], str | None] = {}
    for name, lat, lon, rad in sorted(sites):
        memo = build_memo(lat, lon, rad)
        if memo["uses_demo"]:
            print(f"WARNING: {name} used DEMO DATA; its rows are not a valid backtest. Re-run when live APIs respond.")
        for i in memo["issues"]:
            grades[(name, i["issue_id"])] = i["grade"]
    out = compare(rows, grades)
    for d in out["details"]:
        print(f"{d['site_name']:20} {d['issue_id']:24} NRC={d['nrc_finding']:9} ours={str(d['ours']):9} {d['result']}")
    print(f"\nCompared: {out['compared']}  Agree: {out['agree']}  Not assessed (excluded): {out['not_assessed']}")
    if out["rate"] is None:
        print("Agreement rate: n/a (no comparable rows)")
        return 0
    print(f"Agreement rate: {out['rate']:.1%}")
    target = config.load_config()["backtest"].get("target_agreement_rate")
    if target is None:
        print("Target: not set in config.yaml (backtest.target_agreement_rate)")
        return 0
    met = out["rate"] >= target
    print(f"Target: {target:.1%} -> {'MET' if met else 'NOT MET'}")
    return 0 if met else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
