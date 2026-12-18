"""HTTP GET-JSON with retries, timeouts and a 24h on-disk cache."""
from __future__ import annotations

import hashlib
import json
import logging
import time
from datetime import datetime, timezone
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from . import config

log = logging.getLogger(__name__)


class ApiError(RuntimeError):
    """Upstream API failed (network, HTTP error, or ArcGIS error payload)."""


def _session() -> requests.Session:
    cfg = config.load_config()["http"]
    retry = Retry(
        total=cfg["retries"],
        backoff_factor=cfg["backoff_s"],
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
    )
    s = requests.Session()
    s.mount("https://", HTTPAdapter(max_retries=retry))
    s.headers["User-Agent"] = "GridLight-SiteMemo/0.1 (screening aid)"
    return s


def _key(url: str, params: dict[str, Any]) -> str:
    return hashlib.sha256((url + json.dumps(params, sort_keys=True)).encode()).hexdigest()


def cached_get_json(url: str, params: dict[str, Any]) -> tuple[dict[str, Any], str, bool]:
    """Return (json, retrieved_at_iso, from_cache). Raises ApiError on failure.

    `retrieved_at` is when the data was originally fetched, even on a cache hit.
    """
    if config.force_demo():
        raise ApiError("GRIDLIGHT_FORCE_DEMO=1")
    cfg = config.load_config()
    ttl = cfg["cache"]["ttl_hours"] * 3600
    cdir = config.cache_dir()
    cdir.mkdir(parents=True, exist_ok=True)
    path = cdir / f"{_key(url, params)}.json"

    if path.exists():
        try:
            entry = json.loads(path.read_text())
            if time.time() - entry["fetched_epoch"] < ttl:
                log.info("cache hit %s", url)
                return entry["data"], entry["retrieved_at"], True
        except (ValueError, KeyError):
            log.warning("corrupt cache file %s; refetching", path)

    try:
        resp = _session().get(url, params=params, timeout=cfg["http"]["timeout_s"])
        resp.raise_for_status()
        data = resp.json()
    except (requests.RequestException, ValueError) as exc:
        raise ApiError(f"{url}: {exc}") from exc
    if isinstance(data, dict) and "error" in data:
        raise ApiError(f"{url}: ArcGIS error {data['error']}")

    now = datetime.now(timezone.utc)
    entry = {"fetched_epoch": now.timestamp(), "retrieved_at": now.isoformat(timespec="seconds"), "data": data}
    path.write_text(json.dumps(entry))
    log.info("fetched %s", url)
    return data, entry["retrieved_at"], False
