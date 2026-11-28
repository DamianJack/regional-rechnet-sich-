"""Tiny JSON file cache for API responses (data/cache/).

Once a location, route or OSM query has been fetched, it is stored on disk,
so a live demo still works if the venue Wi-Fi or an API goes down.
"""

import hashlib
import json

from . import config


def _path(namespace: str, key: str):
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:20]
    return config.CACHE_DIR / f"{namespace}_{digest}.json"


def get(namespace: str, key: str):
    p = _path(namespace, key)
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
    return None


def put(namespace: str, key: str, value) -> None:
    try:
        config.CACHE_DIR.mkdir(parents=True, exist_ok=True)
        _path(namespace, key).write_text(json.dumps(value), encoding="utf-8")
    except OSError:
        pass  # caching is best-effort
