"""NPS National Register of Historic Places (public, non-sensitive properties only). Verified live: layers 0 (points), 1 (polygons)."""
from __future__ import annotations

import json

from ..models import Evidence
from .base import Connector

BASE = "https://mapservices.nps.gov/arcgis/rest/services/cultural_resources/nrhp_locations/MapServer"
_STATS = json.dumps([{"statisticType": "count", "onStatisticField": "OBJECTID", "outStatisticFieldName": "n"}])


class NrhpConnector(Connector):
    name = "nps_nrhp"
    source_name = "NPS National Register of Historic Places"
    layer_url = f"{BASE}/0"

    def _fetch_live(self, lat: float, lon: float, radius_km: float) -> list[Evidence]:
        self.layer_url = f"{BASE}/0"
        stats, retrieved_at = self._query({**self._geom(lat, lon, radius_km), "outStatistics": _STATS,
                                           "groupByFieldsForStatistics": "Is_NHL", "returnGeometry": "false"})
        listed = nhl = 0
        for f in stats.get("features", []):
            n = f["attributes"]["n"] or 0
            listed += n
            nhl += n if f["attributes"]["Is_NHL"] else 0
        sample, _ = self._query({**self._geom(lat, lon, radius_km), "outFields": "RESNAME,ResType,City,State,Is_NHL",
                                 "returnGeometry": "false", "resultRecordCount": 8, "orderByFields": "RESNAME"})
        names = [f"{a['RESNAME']} ({a['City']}, {a['State']})" for a in (f["attributes"] for f in sample.get("features", []))]
        self.layer_url = f"{BASE}/1"
        inside, _ = self._query({**self._geom(lat, lon, None), "returnCountOnly": "true"})
        self.layer_url = f"{BASE}/0"
        inside_n = int(inside.get("count", 0))
        caveat = " NRHP excludes sensitive/restricted properties and unsurveyed resources; absence is not evidence of no resources. SHPO/THPO consultation is still required."
        if listed:
            summary = (f"{listed} NRHP-listed point location(s) ({nhl} National Historic Landmarks) within {radius_km} km. "
                       f"Examples: {'; '.join(names)}{'…' if listed > len(names) else ''}. Site point {'IS' if inside_n else 'is NOT'} inside a mapped NRHP boundary.{caveat}")
        else:
            summary = f"No NRHP-listed point locations within {radius_km} km. Site point {'IS' if inside_n else 'is NOT'} inside a mapped NRHP boundary.{caveat}"
        return [Evidence(source=self.source_name, url=BASE, retrieved_at=retrieved_at, summary=summary,
                         raw={"examples": names, "metrics": {"nrhp_listed_in_radius": listed, "nhl_in_radius": nhl,
                                                             "site_inside_boundary": int(inside_n > 0)}})]
