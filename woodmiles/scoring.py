"""WoodMiles score: one number (0-100) per regional sawmill, used for the heat map and ranking.

    score = 45 % distance & CO2   (fewer truck km = less CO2; both depend only on distance)
          + 45 % cost             (price difference + climate cost saved, in EUR per m3)
          + 10 % contact          (website known, or the sawmill is on your own supplier list)

Each part is on a fixed 0-100 scale, so a score means the same thing in every search:

    distance part = 100 x (1 - road km / max km)              max km = 1.5 x search radius
    cost part     = 50 + 50 x net benefit / max climate gain   (clamped to 0-100)
        net benefit      = (current price - regional price) + CO2 saved x climate cost / volume
        max climate gain = current CO2 x climate cost / volume   (the saving of a 0 km sawmill)
"""

from typing import Dict, List

from . import emissions

WEIGHTS = {"distance": 0.45, "cost": 0.45, "contact": 0.10}


def _clamp(x: float) -> float:
    return max(0.0, min(100.0, x))


def score_sawmills(mills: List[Dict], *, current_km: float, tonnes: float, g_per_tkm: float,
                   volume_m3: float, current_price: float, regional_price: float,
                   climate_eur_per_t: float, radius_km: float) -> List[Dict]:
    """Adds score fields to each sawmill dict (needs 'road_km'); returns them ranked best first.

    Added fields: score, rank, parts {distance, cost, contact}, co2_t, co2_saved_t,
    net_eur_per_m3, pays_off.
    """
    co2_current = emissions.co2_tonnes(tonnes, current_km, g_per_tkm)
    max_gain = emissions.break_even_premium_eur_per_m3(co2_current, climate_eur_per_t, volume_m3) or 1.0
    max_km = max(1.0, 1.5 * radius_km)
    out = []
    for m in mills:
        km = float(m["road_km"])
        co2 = emissions.co2_tonnes(tonnes, km, g_per_tkm)
        saved = co2_current - co2
        net = (current_price - regional_price) + emissions.break_even_premium_eur_per_m3(
            saved, climate_eur_per_t, volume_m3)
        parts = {
            "distance": _clamp(100 * (1 - km / max_km)),
            "cost": _clamp(50 + 50 * net / max_gain),
            "contact": 100.0 if (m.get("website") or m.get("source") == "Own list") else 0.0,
        }
        score = sum(parts[k] * w for k, w in WEIGHTS.items())
        out.append({**m, "score": round(score, 1), "parts": {k: round(v, 1) for k, v in parts.items()},
                    "co2_t": co2, "co2_saved_t": saved, "net_eur_per_m3": net, "pays_off": net >= 0})
    out.sort(key=lambda m: (-m["score"], m["road_km"]))
    for r, m in enumerate(out, 1):
        m["rank"] = r
    return out
