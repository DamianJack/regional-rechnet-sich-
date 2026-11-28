"""Offline tests for the calculation core (no internet needed):  python -m pytest -q"""

import pandas as pd
import pytest

from woodmiles import emissions
from woodmiles.badge import badge_svg, regional_share
from woodmiles.data_loader import load_co2_prices, load_emission_factors, load_materials
from woodmiles.geo import haversine_km


def test_reference_tables_load():
    assert load_emission_factors().loc["truck_articulated", "g_co2e_per_tkm"] == pytest.approx(100.5)
    assert load_materials().loc["spruce_fir", "density_t_per_m3"] == pytest.approx(0.47)
    assert load_co2_prices().loc["uba_climate_cost_2026", "eur_per_t"] == 350


def test_co2_formula():
    t = emissions.annual_tonnes(60, 0.47)            # 28.2 t
    assert t == pytest.approx(28.2)
    co2 = emissions.co2_tonnes(t, 1450, 101)          # 28.2 * 1450 * 101 / 1e6
    assert co2 == pytest.approx(4.1297, rel=1e-3)


def test_break_even():
    assert emissions.break_even_premium_eur_per_m3(4.0, 350, 60) == pytest.approx(23.333, rel=1e-3)
    assert emissions.break_even_premium_eur_per_m3(4.0, 350, 0) == 0.0


def test_haversine_wuerzburg_frankfurt():
    km = haversine_km(49.7913, 9.9534, 50.1109, 8.6821)   # ~ 97 km straight line
    assert 90 < km < 105


def test_badge_share():
    df = pd.DataFrame({"annual_volume_m3": [60, 15, 10, 20], "road_km": [45, 80, 950, 60]})
    assert regional_share(df, 100) == pytest.approx(95 / 105 * 100)
    assert "90 %" in badge_svg(90.4, 100)
