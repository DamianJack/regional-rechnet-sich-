"""Truck road distances via openrouteservice (driving-hgv), with an offline fallback."""

from dataclasses import dataclass, field
from typing import List, Tuple

import requests

from . import cache, config
from .geo import haversine_km

LatLon = Tuple[float, float]


@dataclass
class Route:
    km: float
    method: str                      # how the distance was obtained
    path: List[List[float]] = field(default_factory=list)  # [[lon, lat], ...] for the map


def _fallback(a: LatLon, b: LatLon) -> Route:
    km = haversine_km(a[0], a[1], b[0], b[1]) * config.ROAD_DETOUR_FACTOR
    return Route(km, f"estimate (straight line x {config.ROAD_DETOUR_FACTOR})", [[a[1], a[0]], [b[1], b[0]]])


def truck_route(a: LatLon, b: LatLon, api_key: str = "") -> Route:
    """Road route a -> b for a truck. Falls back to straight line x detour factor."""
    key = f"{a[0]:.5f},{a[1]:.5f}->{b[0]:.5f},{b[1]:.5f}"
    cached = cache.get("route", key)
    if cached:
        return Route(**cached)
    if not api_key:
        return _fallback(a, b)
    try:
        r = requests.post(
            f"{config.ORS_BASE_URL}/v2/directions/{config.ORS_PROFILE}/geojson",
            json={"coordinates": [[a[1], a[0]], [b[1], b[0]]]},
            headers={"Authorization": api_key, "Content-Type": "application/json"},
            timeout=config.HTTP_TIMEOUT_S,
        )
        r.raise_for_status()
        feat = r.json()["features"][0]
        route = Route(
            km=feat["properties"]["summary"]["distance"] / 1000,
            method="openrouteservice (truck route)",
            path=feat["geometry"]["coordinates"],
        )
        cache.put("route", key, route.__dict__)
        return route
    except (requests.RequestException, KeyError, IndexError, ValueError):
        return _fallback(a, b)


def truck_distances(origin: LatLon, destinations: List[LatLon], api_key: str = "") -> Tuple[List[float], str]:
    """Road km from origin to every destination in ONE matrix request.

    Returns (list_of_km, method). Unreachable points get the fallback estimate.
    """
    fallback = [haversine_km(origin[0], origin[1], d[0], d[1]) * config.ROAD_DETOUR_FACTOR for d in destinations]
    fb_method = f"estimate (straight line x {config.ROAD_DETOUR_FACTOR})"
    if not destinations or not api_key:
        return fallback, fb_method

    key = f"{origin}|{destinations}"
    cached = cache.get("matrix", key)
    if cached:
        return cached, "openrouteservice (truck matrix)"
    try:
        locs = [[origin[1], origin[0]]] + [[d[1], d[0]] for d in destinations]
        r = requests.post(
            f"{config.ORS_BASE_URL}/v2/matrix/{config.ORS_PROFILE}",
            json={"locations": locs, "sources": [0], "metrics": ["distance"], "units": "km"},
            headers={"Authorization": api_key, "Content-Type": "application/json"},
            timeout=config.HTTP_TIMEOUT_S,
        )
        r.raise_for_status()
        raw = r.json()["distances"][0][1:]
        km = [v if v is not None else fb for v, fb in zip(raw, fallback)]
        cache.put("matrix", key, km)
        return km, "openrouteservice (truck matrix)"
    except (requests.RequestException, KeyError, IndexError, ValueError):
        return fallback, fb_method
