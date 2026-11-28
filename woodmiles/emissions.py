"""Pure calculation functions (no web access) – easy to test and explain.

Core formula:
    CO2 [t/year] = volume [m3/year] x density [t/m3] x road distance [km] x factor [g CO2e/tkm] / 1,000,000
"""


def annual_tonnes(volume_m3: float, density_t_per_m3: float) -> float:
    """Weight of the wood bought per year."""
    return volume_m3 * density_t_per_m3


def tonne_km(tonnes: float, km: float) -> float:
    """Transport work: tonnes moved x kilometres."""
    return tonnes * km


def co2_tonnes(tonnes: float, km: float, g_per_tkm: float) -> float:
    """Transport CO2e in tonnes (g -> t = / 1,000,000)."""
    return tonne_km(tonnes, km) * g_per_tkm / 1_000_000


def co2_cost_eur(co2_t: float, eur_per_t: float) -> float:
    return co2_t * eur_per_t


def break_even_premium_eur_per_m3(co2_saved_t: float, eur_per_t: float, volume_m3: float) -> float:
    """How much MORE per m3 the regional wood may cost before the CO2 saving is used up."""
    if volume_m3 <= 0:
        return 0.0
    return co2_saved_t * eur_per_t / volume_m3
