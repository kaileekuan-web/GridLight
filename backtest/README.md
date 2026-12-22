# Backtest harness

Compares GridLight's grades to an answer key of NRC findings. **No data is included and no results are claimed.**

## Fill in the answer key
1. `cp backtest/answer_key_template.csv backtest/answer_key.csv`
2. Add one row per (site, issue). Columns:
   - `issue_id`: an id from `issues.yaml`
   - `nrc_finding`: `Small`, `Moderate` or `Large`, as stated by the NRC
   - `source`: the exact document and section (e.g. the NRC environmental impact statement) you took it from
   - `site_name`, `lat`, `lon`, `radius_km`: needed so the script can re-run our pipeline for that site
     (extra columns beyond the three requested: issue id, finding, source)
   - Optional columns: `page` (page in `source`), `driver` (what drove the finding), `crosswalk_note` (how the NRC finding maps to our issue), `grader` (who entered or checked the row)
3. Only enter findings you have verified in the NRC document. Do not guess.

## Run
```
.venv/bin/python -m backtest.run_backtest            # uses backtest/answer_key.csv
```
- Issues we leave "Not assessed: data gap" are excluded from the rate and counted separately.
- Set the target in `config.yaml` → `backtest.target_agreement_rate` (a fraction, e.g. `0.8`). It ships unset.
- If any site's run used DEMO DATA, the script prints an error to stderr, **exits with code 2 and prints no metrics**; re-run when live APIs respond.
- Metrics (counts and percentages are always shown):
  - **Exact agreement**: of assessed rows, the share where our grade equals the NRC finding.
  - **Recall**: of assessed rows where the NRC finding is Moderate or Large, the share where we also graded Moderate or Large.
  - **Strict recall**: the same caught count divided by all Moderate/Large rows, counting "not assessed" rows as misses.
  - **Coverage on non-Small NRC findings**: assessed Moderate/Large rows over all Moderate/Large rows.
- `issue_id` must match an id in `issues.yaml` (the 17 NUREG-2249 Category 2 issues). Category 2 issues have no NRC SMALL/MODERATE/LARGE finding in the GEIS itself ("Undetermined"); use project-specific findings, such as those in a site's supplemental EIS, and cite them in `source`.
