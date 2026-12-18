"""Connector interface: fetch(lat, lon, radius_km) -> list[Evidence]."""
from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from typing import Any

from .. import demo_data
from ..cache import cached_get_json
from ..models import Evidence

log = logging.getLogger(__name__)


class Connector(ABC):
    name: str  # short id used in rule metrics, e.g. "nwi"
    source_name: str  # human-readable
    layer_url: str  # public ArcGIS REST layer

    def fetch(self, lat: float, lon: float, radius_km: float) -> list[Evidence]:
        """Fetch live evidence; on any failure fall back to labeled DEMO DATA."""
        try:
            evidence = self._fetch_live(lat, lon, radius_km)
        except Exception as exc:  # noqa: BLE001 - any failure must degrade to demo data
            log.warning("%s live fetch failed (%s); using DEMO DATA", self.name, exc)
            return demo_data.demo_evidence(self.name, self.source_name, self.layer_url, str(exc))
        for ev in evidence:
            ev.connector = self.name
        return evidence

    @abstractmethod
    def _fetch_live(self, lat: float, lon: float, radius_km: float) -> list[Evidence]: ...

    # --- helper shared by the ArcGIS connectors ---
    def _query(self, params: dict[str, Any]) -> tuple[dict[str, Any], str]:
        base = {"f": "json", "where": "1=1", "inSR": 4326, "spatialRel": "esriSpatialRelIntersects"}
        data, retrieved_at, _ = cached_get_json(f"{self.layer_url}/query", {**base, **params})
        return data, retrieved_at

    @staticmethod
    def _geom(lat: float, lon: float, radius_km: float | None) -> dict[str, Any]:
        p: dict[str, Any] = {"geometry": f"{lon},{lat}", "geometryType": "esriGeometryPoint"}
        if radius_km:
            p.update({"distance": radius_km, "units": "esriSRUnit_Kilometer"})
        return p
