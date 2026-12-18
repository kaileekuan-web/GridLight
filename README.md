# GridLight Site Memo (local MVP)

Grades a candidate reactor site on a seed list of NRC-style environmental issues from public data and produces an
expert-reviewable, printable memo. **Screening aid. Not a licensing document or legal advice.**

## Run (under 5 minutes)
Requires Python 3.11 and internet access (live ArcGIS APIs, Leaflet and font CDNs, OpenStreetMap tiles).

```bash
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload          # open http://localhost:8000
```
1. Click the map (or type lat/lon) and set a radius, then **Generate memo**.
2. Review the memo, **Approve** it as a reviewer (this removes the DRAFT watermark), or **Print / save as PDF**.
3. **Save site**, then **Re-run** from *Saved sites* to see what changed.

Useful demo sites: `42.0, -93.6` (Iowa, in a flood zone), `25.435, -80.331` (Florida coast, critical habitat nearby),
`46.2, -119.5` (WA, no FEMA digital map, so a flood-data gap shows).
Offline rehearsal: `GRIDLIGHT_FORCE_DEMO=1 uvicorn app.main:app` shows the DEMO DATA fallback.

## Tests
```bash
pytest -q      # no network; uses fixtures and fake connectors
```

## Data sources (endpoints verified by live query)
| Connector | Endpoint | Fields used |
|---|---|---|
| USFWS National Wetlands Inventory | `fwspublicservices.wim.usgs.gov/.../Wetlands/MapServer/0` | WETLAND_TYPE, ACRES |
| FEMA National Flood Hazard Layer | `hazards.fema.gov/.../public/NFHL/MapServer/28` | FLD_ZONE, SFHA_TF, ZONE_SUBTY |
| USFWS Final Critical Habitat | `services.arcgis.com/QVENGdaPbd4LUkLV/.../USFWS_Critical_Habitat/FeatureServer/0` | comname, sciname, listing_status |
| Historic / cultural | stub: "manual evidence required" | none |

Responses are cached 24 h in `data/cache/` with timeouts and retries (`config.yaml`). On failure a connector returns
evidence marked **DEMO DATA**, and the memo shows that.

## How grading works
`issues.yaml` defines issues, connector metrics and thresholds. `app/rules.py` takes the highest level across rules that had data
(Small / Moderate / Large) and lists the rule trace and evidence IDs. No evidence means "Not assessed: data gap", never a grade.
**All thresholds are placeholders for expert review. The six issues are a seed list; replace with the 17 Category 2 issues
of NUREG-2249 (TODO in the file).**

## Layout
`app/` FastAPI app, connectors, rules, memo, monitoring · `issues.yaml` · `config.yaml` · `backtest/` (empty answer-key template + script) · `tests/`

## Limitations
- US only. Proxy metrics (e.g. NWI acreage for fish habitat/water quality) indicate exposure, not impact.
- No authentication; reviewer name is self-reported text. Not suitable for multi-user use as is.
- Backtest ships with no data and no results.
