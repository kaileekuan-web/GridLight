"""Settings: config.yaml + optional .env + issues.yaml loaders."""
from __future__ import annotations

import logging
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path = ROOT / ".env") -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip())


_load_dotenv()
logging.basicConfig(
    level=os.environ.get("GRIDLIGHT_LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)


def _path(env: str, default: str) -> Path:
    p = Path(os.environ.get(env, default))
    return p if p.is_absolute() else ROOT / p


def db_path() -> Path:
    return _path("GRIDLIGHT_DB_PATH", "data/gridlight.db")


def cache_dir() -> Path:
    return _path("GRIDLIGHT_CACHE_DIR", "data/cache")


def force_demo() -> bool:
    return os.environ.get("GRIDLIGHT_FORCE_DEMO", "0") == "1"


@lru_cache(maxsize=1)
def load_config() -> dict[str, Any]:
    return yaml.safe_load((ROOT / "config.yaml").read_text())


@lru_cache(maxsize=1)
def load_issues_file() -> dict[str, Any]:
    return yaml.safe_load((ROOT / "issues.yaml").read_text())
