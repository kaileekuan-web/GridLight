"""Stub: historic and cultural resources have no automated connector in this MVP."""
from __future__ import annotations

from datetime import datetime, timezone

from ..models import Evidence
from .base import Connector


class HistoricStubConnector(Connector):
    name = "historic_stub"
    source_name = "Historic and cultural resources (manual)"
    layer_url = "https://www.nps.gov/subjects/nationalregister/database-research.htm"

    def fetch(self, lat: float, lon: float, radius_km: float) -> list[Evidence]:
        return [
            Evidence(
                source=self.source_name,
                url=self.layer_url,
                retrieved_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                summary="Manual evidence required. No automated data was retrieved. A qualified reviewer must obtain NRHP / State and Tribal historic preservation office records.",
                raw={"metrics": {}},
                connector=self.name,
                manual_required=True,
            )
        ]

    def _fetch_live(self, lat: float, lon: float, radius_km: float) -> list[Evidence]:  # pragma: no cover
        raise NotImplementedError
