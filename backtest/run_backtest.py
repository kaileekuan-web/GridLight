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
    ns_compared = ns_caught = ns_not_assessed = 0  # rows where the NRC finding is not Small
    details = []
    for r in rows:
        key = (r["site_name"], r["issue_id"])
        nrc = VALID.get(r["nrc_finding"].strip().lower())
        ours = grades.get(key)
        if nrc is None:
            details.append({**r, "ours": ours, "result": "skipped (unrecognised NRC finding)"})
        elif ours is None:
            not_assessed += 1
            ns_not_assessed += nrc != "Small"
            details.append({**r, "ours": None, "result": "not assessed"})
        else:
            compared += 1
            ok = ours == nrc
            agree += ok
            if nrc != "Small":
                ns_compared += 1
                ns_caught += ours != "Small"  # recall: we flagged it as Moderate or Large too
            details.append({**r, "ours": ours, "result": "agree" if ok else "DISAGREE"})
    return {"compared": compared, "agree": agree, "not_assessed": not_assessed,
            "rate": (agree / compared) if compared else None,
            "nonsmall_compared": ns_compared, "nonsmall_caught": ns_caught,
            "nonsmall_not_assessed": ns_not_assessed,
            "recall": (ns_caught / ns_compared) if ns_compared else None,
            "nonsmall_total": ns_compared + ns_not_assessed,
            "strict_recall": (ns_caught / (ns_compared + ns_not_assessed)) if ns_compared + ns_not_assessed else None,
            "coverage": (ns_compared / (ns_compared + ns_not_assessed)) if ns_compared + ns_not_assessed else None,
            "details": details}


def main(argv: list[str], memo_fn=build_memo) -> int:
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
    demo_sites = []
    for name, lat, lon, rad in sorted(sites):
        memo = memo_fn(lat, lon, rad)
        if memo["uses_demo"]:
            demo_sites.append(name)
        for i in memo["issues"]:
            grades[(name, i["issue_id"])] = i["grade"]
    if demo_sites:
        print(f"ERROR: DEMO DATA used for: {', '.join(demo_sites)}. Not a valid backtest; no metrics reported. "
              "Re-run when live APIs respond.", file=sys.stderr)
        return 2
    out = compare(rows, grades)
    for d in out["details"]:
        print(f"{d['site_name']:20} {d['issue_id']:24} NRC={d['nrc_finding']:9} ours={str(d['ours']):9} {d['result']}")
    print(f"\nCompared: {out['compared']}  Agree: {out['agree']}  Not assessed (excluded): {out['not_assessed']}")
    print(f"Recall on non-Small NRC findings: {out['nonsmall_caught']}/{out['nonsmall_compared']}"
          + (f" ({out['recall']:.1%})" if out["recall"] is not None else " (n/a)")
          + f"  Not assessed (excluded): {out['nonsmall_not_assessed']}")
    ns_total = out["nonsmall_compared"] + out["nonsmall_not_assessed"]
    strict = f" ({out['nonsmall_caught'] / ns_total:.1%})" if ns_total else " (n/a)"
    cov = f" ({out['nonsmall_compared'] / ns_total:.1%})" if ns_total else " (n/a)"
    print(f"Strict recall (not assessed = miss): {out['nonsmall_caught']}/{ns_total}{strict}")
    print(f"Coverage on non-Small NRC findings: {out['nonsmall_compared']}/{ns_total}{cov}")
    if out["rate"] is None:
        print("Exact agreement: n/a (no comparable rows)")
        return 0
    print(f"Exact agreement: {out['agree']}/{out['compared']} ({out['rate']:.1%})")
    target = config.load_config()["backtest"].get("target_agreement_rate")
    if target is None:
        print("Target: not set in config.yaml (backtest.target_agreement_rate)")
        return 0
    met = out["rate"] >= target
    print(f"Target: {target:.1%} -> {'MET' if met else 'NOT MET'}")
    return 0 if met else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
