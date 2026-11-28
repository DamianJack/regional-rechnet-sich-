"""Geocoding (address -> coordinates) and straight-line distance."""

import math
from dataclasses import dataclass
from typing import Optional

import requests

from . import cache, config


@dataclass
class Location:
    query: str
    label: str
    lat: float
    lon: float
    source: str  # "openrouteservice" | "nominatim" | "input"

    @property
    def latlon(self):
        return (self.lat, self.lon)


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in km."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _geocode_ors(text: str, api_key: str) -> Optional[Location]:
    r = requests.get(
        config.ORS_GEOCODE_URL,
        params={"api_key": api_key, "text": text, "size": 1},
        timeout=config.HTTP_TIMEOUT_S,
    )
    r.raise_for_status()
    feats = r.json().get("features", [])
    if not feats:
        return None
    lon, lat = feats[0]["geometry"]["coordinates"]
    return Location(text, feats[0]["properties"].get("label", text), lat, lon, "openrouteservice")


def _geocode_nominatim(text: str) -> Optional[Location]:
    r = requests.get(
        config.NOMINATIM_URL,
        params={"q": text, "format": "json", "limit": 1},
        headers={"User-Agent": config.USER_AGENT},
        timeout=config.HTTP_TIMEOUT_S,
    )
    r.raise_for_status()
    res = r.json()
    if not res:
        return None
    return Location(text, res[0].get("display_name", text), float(res[0]["lat"]), float(res[0]["lon"]), "nominatim")


def geocode(text: str, api_key: str = "") -> Optional[Location]:
    """Address/town -> Location. Tries cache, then openrouteservice, then Nominatim (OSM)."""
    text = text.strip()
    if not text:
        return None
    cached = cache.get("geocode", text.lower())
    if cached:
        return Location(**cached)

    loc = None
    if api_key:
        try:
            loc = _geocode_ors(text, api_key)
        except requests.RequestException:
            loc = None
    if loc is None:
        try:
            loc = _geocode_nominatim(text)
        except requests.RequestException:
            loc = None
    if loc is not None:
        cache.put("geocode", text.lower(), loc.__dict__)
    return loc
