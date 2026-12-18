"""Essential Fish Habitat polygons.

Source: EPA NEPAssist HabitatData layer 2, which republishes NOAA/NMFS EFH designations
(verified live). It is a secondary copy; NOAA's EFH Mapper is the authority.
"""
from __future__ import annotations

import json

from ..models import Evidence
from .base import Connector

_STATS = json.dumps([{"statisticType": "count", "onStatisticField": "OBJECTID", "outStatisticFieldName": "n"}])


class EfhConnector(Connector):
    name = "noaa_efh"
    source_name = "Essential Fish Habitat (NOAA data via EPA NEPAssist)"
    layer_url = "https://geopub.epa.gov/ArcGIS/rest/services/NEPAssist/HabitatData/MapServer/2"

    def _fetch_live(self, lat: float, lon: float, radius_km: float) -> list[Evidence]:
        area, retrieved_at = self._query({**self._geom(lat, lon, radius_km), "outStatistics": _STATS,
                                          "groupByFieldsForStatistics": "SITENAME_L,TYPE", "returnGeometry": "false"})
        at_site, _ = self._query({**self._geom(lat, lon, None), "returnCountOnly": "true"})
        rows = [f["attributes"] for f in area.get("features", [])]
        total = sum(r["n"] or 0 for r in rows)
        hapc = sum((r["n"] or 0) for r in rows if "HAPC" in (r["TYPE"] or "").upper())
        names = sorted({(r["SITENAME_L"] or "unnamed").strip() for r in rows})
        inside = int(at_site.get("count", 0) > 0)
        if total:
            summary = (f"{total} EFH polygon(s) for {len(names)} named habitat/species group(s) intersect the {radius_km} km radius "
                       f"({hapc} designated as HAPC): {', '.join(names[:12])}{'…' if len(names) > 12 else ''}. "
                       f"Site point {'IS' if inside else 'is NOT'} inside EFH.")
        else:
            summary = f"No EFH polygons intersect the {radius_km} km radius in this dataset (EFH applies to waters and tidal habitat)."
        return [Evidence(source=self.source_name, url=self.layer_url, retrieved_at=retrieved_at, summary=summary,
                         raw={"groups": names, "metrics": {"efh_features_in_radius": total, "efh_groups_in_radius": len(names),
                                                           "hapc_features_in_radius": hapc, "site_in_efh": inside}})]
