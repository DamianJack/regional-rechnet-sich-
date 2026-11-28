"""Find regional sawmills: OpenStreetMap (Overpass API) + your own list in data/inputs/."""

import pandas as pd
import requests

from . import cache, config
from .data_loader import load_regional_suppliers
from .geo import geocode, haversine_km

COLUMNS = ["name", "city", "lat", "lon", "price_eur_per_m3", "website", "source", "osm_url"]


def _overpass_query(lat: float, lon: float, radius_km: float) -> str:
    r = int(radius_km * 1000)
    return f"""
    [out:json][timeout:40];
    (
      nwr["craft"="sawmill"](around:{r},{lat},{lon});
      nwr["industrial"="sawmill"](around:{r},{lat},{lon});
      nwr["man_made"="works"]["product"~"timber|wood|lumber|Holz|Schnittholz",i](around:{r},{lat},{lon});
      nwr["shop"="timber"](around:{r},{lat},{lon});
    );
    out center tags;
    """


def _parse_overpass(elements) -> pd.DataFrame:
    rows, seen = [], set()
    for el in elements:
        lat = el.get("lat") or el.get("center", {}).get("lat")
        lon = el.get("lon") or el.get("center", {}).get("lon")
        if lat is None or lon is None:
            continue
        tags = el.get("tags", {})
        name = tags.get("name") or tags.get("operator")
        if not name:
            continue  # skip unnamed entries: they can't be contacted or shown in a demo
        # same name within 2 km = the same mill mapped twice (e.g. as a point and as an area)
        if any(n == name and haversine_km(lat, lon, a, b) < 2 for n, a, b in seen):
            continue
        seen.add((name, lat, lon))
        rows.append({
            "name": name,
            "city": tags.get("addr:city") or tags.get("addr:place") or "",
            "lat": lat,
            "lon": lon,
            "price_eur_per_m3": None,
            "website": tags.get("website") or tags.get("contact:website") or "",
            "source": "OpenStreetMap",
            "osm_url": f"https://www.openstreetmap.org/{el['type']}/{el['id']}",
        })
    return pd.DataFrame(rows, columns=COLUMNS)


def find_osm_sawmills(lat: float, lon: float, radius_km: float):
    """Returns (DataFrame, error_message_or_None)."""
    key = f"{lat:.4f},{lon:.4f},{radius_km}"
    cached = cache.get("overpass", key)
    if cached is not None:
        return _parse_overpass(cached), None

    last_err = None
    for url in config.OVERPASS_URLS:
        try:
            r = requests.post(
                url,
                data={"data": _overpass_query(lat, lon, radius_km)},
                headers={"User-Agent": config.USER_AGENT},
                timeout=60,
            )
            r.raise_for_status()
            elements = r.json().get("elements", [])
            cache.put("overpass", key, elements)
            return _parse_overpass(elements), None
        except (requests.RequestException, ValueError) as e:
            last_err = str(e)
    return pd.DataFrame(columns=COLUMNS), last_err


def load_own_suppliers(api_key: str = "") -> pd.DataFrame:
    """Suppliers from data/inputs/regional_suppliers.csv, geocoded if lat/lon are missing."""
    df = load_regional_suppliers()
    rows = []
    for _, s in df.iterrows():
        lat, lon = s.get("lat"), s.get("lon")
        if pd.isna(lat) or pd.isna(lon):
            loc = geocode(str(s.get("address", "")), api_key)
            if loc is None:
                continue
            lat, lon = loc.lat, loc.lon
        rows.append({
            "name": s.get("name", "Own supplier"),
            "city": str(s.get("address", "")),
            "lat": float(lat),
            "lon": float(lon),
            "price_eur_per_m3": None if pd.isna(s.get("price_eur_per_m3")) else float(s["price_eur_per_m3"]),
            "website": "" if pd.isna(s.get("website")) else s.get("website"),
            "source": "Own list",
            "osm_url": "",
        })
    return pd.DataFrame(rows, columns=COLUMNS)


def find_regional_sawmills(lat: float, lon: float, radius_km: float, api_key: str = ""):
    """OSM sawmills + own list, with straight-line distance, nearest first.

    Returns (DataFrame, error_message_or_None).
    """
    osm, err = find_osm_sawmills(lat, lon, radius_km)
    own = load_own_suppliers(api_key)
    frames = [f for f in (own, osm) if not f.empty]
    if not frames:
        return pd.DataFrame(columns=COLUMNS + ["straight_km"]), err
    df = pd.concat(frames, ignore_index=True)
    df["straight_km"] = [haversine_km(lat, lon, a, b) for a, b in zip(df["lat"], df["lon"])]
    df = df[(df["straight_km"] <= radius_km) | (df["source"] == "Own list")]
    return df.sort_values("straight_km").reset_index(drop=True), err
