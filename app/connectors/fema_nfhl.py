"""FEMA National Flood Hazard Layer (verified live: MapServer layer 28 'Flood Hazard Zones')."""
from __future__ import annotations

import json

from ..models import Evidence
from .base import Connector

_STATS = json.dumps([{"statisticType": "count", "onStatisticField": "OBJECTID", "outStatisticFieldName": "n"}])


class FemaNfhlConnector(Connector):
    name = "fema_nfhl"
    source_name = "FEMA National Flood Hazard Layer"
    layer_url = "https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer/28"

    def _fetch_live(self, lat: float, lon: float, radius_km: float) -> list[Evidence]:
        site, retrieved_at = self._query(
            {**self._geom(lat, lon, None), "outFields": "FLD_ZONE,SFHA_TF,ZONE_SUBTY,STATIC_BFE", "returnGeometry": "false"}
        )
        area, _ = self._query(
            {
                **self._geom(lat, lon, radius_km),
                "outStatistics": _STATS,
                "groupByFieldsForStatistics": "FLD_ZONE,SFHA_TF",
                "returnGeometry": "false",
            }
        )
        zones = [f["attributes"] for f in site.get("features", [])]
        radius_counts = {f"{a['FLD_ZONE']}{' (SFHA)' if a['SFHA_TF'] == 'T' else ''}": a["n"] for a in (f["attributes"] for f in area.get("features", []))}
        sfha_in_radius = sum(a["n"] for a in (f["attributes"] for f in area.get("features", [])) if a["SFHA_TF"] == "T")

        metrics: dict[str, float] = {}
        if zones:
            desc = ", ".join(sorted({f"Zone {z['FLD_ZONE']} ({z['ZONE_SUBTY'] or 'no subtype'})" for z in zones}))
            site_txt = f"Site point falls in {desc}."
            metrics["site_in_sfha"] = int(any(z["SFHA_TF"] == "T" for z in zones))
            metrics["site_coastal_zone"] = int(any((z["FLD_ZONE"] or "").startswith("V") for z in zones))
        else:
            site_txt = "No NFHL flood polygon at the site point (area may be unmapped or have no digital FIRM); site zone unknown."
        if area.get("features"):
            metrics["sfha_features_in_radius"] = sfha_in_radius
            area_txt = f" Flood-zone polygons within {radius_km} km by zone: " + ", ".join(f"{k}: {v}" for k, v in sorted(radius_counts.items())) + "."
        else:
            area_txt = f" No NFHL polygons within {radius_km} km."
        return [
            Evidence(
                source=self.source_name,
                url=self.layer_url,
                retrieved_at=retrieved_at,
                summary=site_txt + area_txt,
                raw={"site_zones": zones, "radius_zone_counts": radius_counts, "metrics": metrics},
            )
        ]
