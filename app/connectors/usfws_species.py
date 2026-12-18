"""USFWS Final Critical Habitat (verified live: FeatureServer layer 0).

Critical habitat is only one slice of species evidence. It is NOT a species list;
an IPaC official species list is still required (see issues.yaml expert notes).
"""
from __future__ import annotations

from ..models import Evidence
from .base import Connector


class CriticalHabitatConnector(Connector):
    name = "critical_habitat"
    source_name = "USFWS Final Critical Habitat"
    layer_url = "https://services.arcgis.com/QVENGdaPbd4LUkLV/ArcGIS/rest/services/USFWS_Critical_Habitat/FeatureServer/0"

    def _fetch_live(self, lat: float, lon: float, radius_km: float) -> list[Evidence]:
        fields = "comname,sciname,listing_status,unitname,fedreg"
        area, retrieved_at = self._query(
            {**self._geom(lat, lon, radius_km), "outFields": fields, "returnGeometry": "false", "resultRecordCount": 1000}
        )
        at_site, _ = self._query({**self._geom(lat, lon, None), "returnCountOnly": "true"})
        feats = [f["attributes"] for f in area.get("features", [])]
        species = sorted({f"{a['comname']} ({a['sciname']}, {a['listing_status']})" for a in feats})
        inside = int(at_site.get("count", 0) > 0)
        truncated = bool(area.get("exceededTransferLimit"))
        if feats:
            summary = (
                f"{len(feats)} final critical-habitat feature(s) for {len(species)} listed taxon/taxa intersect the {radius_km} km radius: "
                + "; ".join(species)
                + f". Site point {'IS' if inside else 'is NOT'} inside a designated unit."
                + (" Result truncated at 1000 features; counts are lower bounds." if truncated else "")
            )
        else:
            summary = f"No final critical habitat intersects the {radius_km} km radius. This does not rule out listed species (IPaC list still needed)."
        return [
            Evidence(
                source=self.source_name,
                url=self.layer_url,
                retrieved_at=retrieved_at,
                summary=summary,
                raw={
                    "features": feats[:50],
                    "truncated": truncated,
                    "metrics": {"units_in_radius": len(feats), "species_in_radius": len(species), "site_inside_unit": inside},
                },
            )
        ]
