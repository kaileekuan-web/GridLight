# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

GridLight Site Memo: a FastAPI app that grades a candidate reactor site on the NRC's 17 Category 2 issues (NUREG-2249, Table 4-1) from public geospatial APIs and produces an expert-reviewable, printable memo. It is a screening aid, not a licensing document. See README.md for the data-source table and user flow.

## Commands

Python 3.11. Use the existing `.venv`.

```bash
pip install -r requirements.txt
export GRIDLIGHT_ADMIN_USER=admin GRIDLIGHT_ADMIN_PASSWORD='...'   # first admin, created only if no users exist; no default
uvicorn app.main:app --reload                                      # http://localhost:8000
GRIDLIGHT_FORCE_DEMO=1 uvicorn app.main:app --reload               # offline: labeled DEMO DATA, no live APIs
python -m pytest -q                                                          # no network needed (fixtures + fake connectors)
python -m pytest tests/test_rules.py::test_no_evidence_is_never_graded -q                           # single test
python -m backtest.run_backtest                                    # needs backtest/answer_key.csv (none shipped)
```

Env vars are listed in `.env.example` (optionally loaded from `.env` by `app/config.py`). No linter is configured.

## Architecture

Pipeline (`app/memo.py:build_memo`): connectors fetch in parallel → evidence is numbered `E1..En` → `app/rules.py:grade_all` grades each issue → data gaps and cost/delay flags are collected.

- **Connectors** (`app/connectors/`): each subclasses `Connector` and implements `_fetch_live(lat, lon, radius_km) -> list[Evidence]`. `fetch()` in the base class catches *any* exception and returns labeled DEMO DATA (`app/demo_data.py`), so connectors never raise. Most are ArcGIS REST layers queried via `_query`, which uses the 24h on-disk cache (`app/cache.py`). `historic_stub` always yields "manual evidence required".
- **Rules** (`app/rules.py`): an issue's grade is the highest level among rules that had data. No evidence means grade `None` ("Not assessed: data gap"), never a guessed grade. Issues with no public data source, and the applicant-provided non-resource issues, are always not assessed. Cumulative Impacts is derived from other grades and is not recomputed after a reviewer override.
- **Config is versioned in the DB** (`app/config_store.py`): `issues.yaml` seeds the 17 issues and thresholds; admin edits in the UI each save a new config version (note required), and a memo records the version that graded it. So editing `issues.yaml` after first run does not change an existing DB's active config.
- **Review workflow** (`app/review.py`, `auth.py`, `audit.py`): reviewers override grades (reason required) and comment; approval records reviewer, time and an integrity hash, removes the DRAFT watermark, and locks the memo. Memo generation/viewing needs no login. Auth is local accounts with scrypt hashes and signed session cookies.
- **Output**: `app/templates/` (Jinja2, Leaflet map via CDN) and server-side PDF in `app/pdf.py` (reportlab, drafts watermarked). `app/monitoring.py` backs saved sites and "re-run to see what changed".
- State lives in SQLite (`GRIDLIGHT_DB_PATH`, default `data/gridlight.db`) plus `data/cache` and `data/.secret`.

## Conventions that matter

- All thresholds and next-step mappings are PLACEHOLDERS for expert review (NUREG-2249 gives none for Category 2). Don't present them as authoritative.
- Preserve the DEMO DATA labeling on fallback evidence; backtest rows that used demo data are invalid.
- Tests inject fake connectors/evidence (`tests/fixtures/evidence.json`, `tests/conftest.py` only adds the repo root to `sys.path`); keep new tests network-free.

## GridLight project rules
- Source of truth for the company: the CNVC application. The MVP is nuclear-only.
- NEVER invent NRC findings, citations, page numbers or thresholds. If unknown, leave blank or write "TBD".
- All thresholds in issues.yaml are PLACEHOLDERS pending expert review. Label them that way.
- The backtest must FAIL (not warn) if any connector returned DEMO DATA.
- Primary backtest metric: recall on non-SMALL and mitigation findings, not exact agreement.
- Keep each test site's own EIS out of the retrieval corpus (no leakage).
- Never commit .env, data/, *.db, or NRC PDFs (corpus/raw/). The source list lives in corpus/SOURCES.md.
- One branch per task, named claude/<task>. Run `python -m pytest -q` before every commit. Open a PR. Never push to main.
