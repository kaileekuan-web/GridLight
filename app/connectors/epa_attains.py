"""EPA ATTAINS assessed waters (Clean Water Act 303(d)/305(b)). Verified live: MapServer layers 1 (lines), 2 (areas)."""
from __future__ import annotations

import json

from ..models import Evidence
from .base import Connector

_STATS = json.dumps([{"statisticType": "count", "onStatisticField": "OBJECTID", "outStatisticFieldName": "n"}])
BASE = "https://gispub.epa.gov/arcgis/rest/services/OW/ATTAINS_Assessment/MapServer"


class AttainsConnector(Connector):
    name = "epa_attains"
    source_name = "EPA ATTAINS assessed waters (303(d) / 305(b))"
    layer_url = f"{BASE}/2"  # areas; lines (layer 1) are queried too

    def _fetch_live(self, lat: float, lon: float, radius_km: float) -> list[Evidence]:
        total = impaired = listed = 0
        retrieved_at = ""
        for layer in (1, 2):
            self.layer_url = f"{BASE}/{layer}"
            data, ts = self._query(
                {**self._geom(lat, lon, radius_km), "outStatistics": _STATS,
                 "groupByFieldsForStatistics": "isimpaired,on303dlist", "returnGeometry": "false"}
            )
            retrieved_at = retrieved_at or ts
            for f in data.get("features", []):
                a = f["attributes"]
                total += a["n"] or 0
                impaired += (a["n"] or 0) if a["isimpaired"] == "Y" else 0
                listed += (a["n"] or 0) if a["on303dlist"] == "Y" else 0
        self.layer_url = f"{BASE}/2"
        if total:
            summary = (f"{total} EPA-assessed water segments/areas intersect the {radius_km} km radius; {impaired} reported as impaired, "
                       f"{listed} on a State 303(d) list. Counts are assessment units, as reported by States.")
        else:
            summary = f"No ATTAINS-assessed waters intersect the {radius_km} km radius (many waters are never assessed)."
        return [Evidence(source=self.source_name, url=BASE, retrieved_at=retrieved_at, summary=summary,
                         raw={"metrics": {"assessed_units_in_radius": total, "impaired_units_in_radius": impaired,
                                          "on_303d_list_in_radius": listed}})]
