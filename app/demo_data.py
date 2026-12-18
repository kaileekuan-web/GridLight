"""Clearly labeled DEMO DATA used only when a live API fails.

These numbers are illustrative placeholders. They are NOT measurements of any
site and must never be presented as real.
"""
from __future__ import annotations

from datetime import datetime, timezone

from .models import Evidence

_DEMO_METRICS: dict[str, dict[str, float]] = {
    "nwi": {"wetland_feature_count": 40, "wetland_acres": 60.0, "water_acres": 20.0, "estuarine_marine_acres": 10.0},
    "fema_nfhl": {"site_in_sfha": 0, "site_coastal_zone": 0, "sfha_features_in_radius": 3},
    "critical_habitat": {"units_in_radius": 1, "species_in_radius": 1, "site_inside_unit": 0},
}


def demo_evidence(connector: str, source: str, url: str, reason: str) -> list[Evidence]:
    metrics = _DEMO_METRICS.get(connector, {})
    return [
        Evidence(
            source=f"DEMO DATA ({source} unavailable)",
            url=url,
            retrieved_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            summary=f"DEMO DATA, not real. Live {source} query failed, so illustrative placeholder values are shown.",
            raw={"metrics": metrics, "live_error": reason},
            connector=connector,
            is_demo=True,
        )
    ]
