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
3. Only enter findings you have verified in the NRC document. Do not guess.

## Run
```
.venv/bin/python -m backtest.run_backtest            # uses backtest/answer_key.csv
```
- Issues we leave "Not assessed: data gap" are excluded from the rate and counted separately.
- Set the target in `config.yaml` → `backtest.target_agreement_rate` (a fraction, e.g. `0.8`). It ships unset.
- Rows that used DEMO DATA trigger a warning and should not be counted as a valid backtest.
- `issue_id` must match an id in `issues.yaml` (the 17 NUREG-2249 Category 2 issues). Category 2 issues have no NRC SMALL/MODERATE/LARGE finding in the GEIS itself ("Undetermined"); use project-specific findings, such as those in a site's supplemental EIS, and cite them in `source`.
