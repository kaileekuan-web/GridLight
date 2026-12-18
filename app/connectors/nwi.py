"""USFWS National Wetlands Inventory (verified live: layer 0, fields WETLAND_TYPE, ATTRIBUTE, ACRES)."""
from __future__ import annotations

import json

from ..models import Evidence
from .base import Connector

_STATS = json.dumps(
    [
        {"statisticType": "count", "onStatisticField": "OBJECTID", "outStatisticFieldName": "n"},
        {"statisticType": "sum", "onStatisticField": "ACRES", "outStatisticFieldName": "acres"},
    ]
)
_WATER_TYPES = {"Riverine", "Lake", "Freshwater Pond"}
_DEEPWATER = "Estuarine and Marine Deepwater"


class NwiConnector(Connector):
    name = "nwi"
    source_name = "USFWS National Wetlands Inventory"
    layer_url = "https://fwspublicservices.wim.usgs.gov/wetlandsmapservice/rest/services/Wetlands/MapServer/0"

    def _fetch_live(self, lat: float, lon: float, radius_km: float) -> list[Evidence]:
        data, retrieved_at = self._query(
            {
                **self._geom(lat, lon, radius_km),
                "outStatistics": _STATS,
                "groupByFieldsForStatistics": "WETLAND_TYPE",
                "returnGeometry": "false",
            }
        )
        by_type: dict[str, dict[str, float]] = {}
        for f in data.get("features", []):
            a = f["attributes"]
            by_type[a.get("WETLAND_TYPE") or "Unclassified"] = {"n": a["n"] or 0, "acres": round(a["acres"] or 0.0, 2)}
        wet = {t: v for t, v in by_type.items() if t != _DEEPWATER}  # open deepwater is not wetland
        count = sum(v["n"] for v in wet.values())
        acres = round(sum(v["acres"] for v in wet.values()), 2)
        water = round(sum(v["acres"] for t, v in by_type.items() if t in _WATER_TYPES), 2)
        estuarine = round(sum(v["acres"] for t, v in by_type.items() if t.startswith("Estuarine and Marine")), 2)
        if by_type:
            breakdown = "; ".join(f"{t}: {v['n']} polygon(s), {v['acres']} ac" for t, v in sorted(by_type.items()))
            summary = (
                f"{count} NWI wetland polygons ({acres} ac, excluding open deepwater) intersect the {radius_km} km search radius. "
                f"{breakdown}. Acres are full polygon areas, not clipped to the radius."
            )
        else:
            summary = f"No NWI-mapped polygons intersect the {radius_km} km radius (NWI coverage can be incomplete)."
        return [
            Evidence(
                source=self.source_name,
                url=self.layer_url,
                retrieved_at=retrieved_at,
                summary=summary,
                raw={
                    "by_type": by_type,
                    "metrics": {
                        "wetland_feature_count": count,
                        "wetland_acres": acres,
                        "water_acres": water,
                        "estuarine_marine_acres": estuarine,
                    },
                },
            )
        ]
