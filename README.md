# GridLight Site Memo

Grades a candidate reactor site on the NRC's **17 Category 2 issues (NUREG-2249, Table 4-1)** from public data and produces
an expert-reviewable, printable memo. **Screening aid. Not a licensing document or legal advice.**

## Run (under 5 minutes)
Requires Python 3.11 and internet access (live public APIs, Leaflet and font CDNs, OpenStreetMap tiles).

```bash
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export GRIDLIGHT_ADMIN_USER=admin GRIDLIGHT_ADMIN_PASSWORD='choose-a-long-password'   # first admin; no default exists
uvicorn app.main:app --reload          # open http://localhost:8000
```
1. Click the map (or type lat/lon), set a radius, **Generate memo**. No login needed to generate or view memos.
2. **Reviewer log in** (admin creates reviewers under *Admin*). Per issue: override the grade (reason required) and comment.
3. **Approve**: records the reviewer, time and an integrity hash, removes the DRAFT watermark and locks the memo.
4. **Download PDF** (server-side, drafts are watermarked) or Print. **Save site**, then **Re-run** to see what changed.
5. *Admin → Thresholds*: experts edit thresholds. Each save is a new versioned config with a required note. Memos record the version that graded them.

Demo sites: `42.0, -93.6` (Iowa: impaired waters, flood zone, NRHP listings), `25.435, -80.331` (Florida coast: EFH, critical habitat),
`46.2, -119.5` (WA: no FEMA digital map, so a data gap). Offline rehearsal: `GRIDLIGHT_FORCE_DEMO=1` shows the DEMO DATA fallback.

## Tests
`pytest -q` runs with no network (fixtures and fake connectors).

## Data sources (each endpoint verified by live query when built)
| Connector | Service | Used for |
|---|---|---|
| USFWS National Wetlands Inventory | `fwspublicservices.wim.usgs.gov/.../Wetlands/MapServer/0` | context (not graded) |
| FEMA National Flood Hazard Layer | `hazards.fema.gov/.../NFHL/MapServer/28` | climate change (flood exposure) |
| USFWS Final Critical Habitat | `services.arcgis.com/QVENGdaPbd4LUkLV/.../USFWS_Critical_Habitat/FeatureServer/0` | ESA species issues |
| EPA ATTAINS assessed waters | `gispub.epa.gov/.../ATTAINS_Assessment/MapServer/1,2` | surface water quality |
| NPS National Register of Historic Places | `mapservices.nps.gov/.../nrhp_locations/MapServer/0,1` | historic/cultural |
| Essential Fish Habitat (NOAA data via EPA NEPAssist) | `geopub.epa.gov/.../HabitatData/MapServer/2` | aquatic ESA / Magnuson-Stevens |
| Historic stub | none | always "manual evidence required" (SHPO/THPO consultation) |

Not wired in: IPaC (no public API without a session), NOAA's own EFH services (unreachable when tested). Responses are cached 24 h with
timeouts and retries. On failure a connector returns evidence marked **DEMO DATA**.

## How grading works
`issues.yaml` seeds the 17 issues (names and sections copied from NUREG-2249 Table 4-1). `app/rules.py` takes the highest level across
rules that had data, lists the rule trace and evidence IDs, and applies a minimum next step where public data covers only part of an issue.
No evidence means **"Not assessed: data gap"**, never a grade. Issues with no public data source (thermal and cooling-discharge effects,
decommissioning, and the five applicant-provided non-resource issues) are always not assessed.

**NUREG-2249 gives no thresholds for Category 2 issues. Every threshold and next-step mapping here is a PLACEHOLDER for expert review.**

## Layout
`app/` FastAPI app (connectors, rules, memo, review, auth, audit, config_store, pdf) · `issues.yaml` · `config.yaml` · `backtest/` · `tests/`

## Limitations
- US only. Public data shows exposure, not impact. Several grades are exposure indicators (see each issue's expert notes).
- Local accounts only (scrypt hashes, signed session cookies, SameSite=strict). No SSO, no CSRF tokens, no TLS. Run behind HTTPS before any shared deployment.
- The PDF has no map and uses a built-in serif font, not Source Serif 4.
- A reviewer override does not recompute the derived Cumulative Impacts issue.
- Backtest ships with no data and no results.
