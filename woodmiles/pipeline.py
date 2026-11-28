"""The WoodMiles pipeline – mirrors the three steps of the hackathon brief.

    STEP 1  "You enter"          -> Inputs              (validate_inputs)
    STEP 2  "Data from the web"  -> WebData             (collect_web_data)
    STEP 3  "Minimum result"     -> ComparisonResult    (compare_suppliers)

`run_pipeline()` runs all three in a row. The Streamlit app calls them one by
one so the user can pick which regional sawmill to compare with.
"""

from dataclasses import dataclass, field
from typing import List, Optional

import pandas as pd

from . import config, emissions
from .data_loader import load_co2_prices, load_emission_factors, load_materials
from .geo import Location, geocode
from .routing import Route, truck_distances, truck_route
from .sawmills import find_regional_sawmills


class PipelineError(Exception):
    """Raised with a user-friendly message when a step cannot continue."""


# ============================================================================
# STEP 1 – You enter
# ============================================================================
@dataclass
class Inputs:
    material_id: str                      # e.g. "spruce_fir" (see data/reference/materials.csv)
    annual_volume_m3: float               # how much is bought per year
    workshop_location: str                # where the carpentry is
    current_supplier_location: str        # where the wood comes from today
    current_price_eur_per_m3: float       # today's price (delivered)
    regional_price_eur_per_m3: Optional[float] = None   # offer/estimate from the regional sawmill
    current_supplier_name: str = "Current supplier"
    transport_mode: str = config.DEFAULT_TRANSPORT_MODE
    search_radius_km: float = config.DEFAULT_SEARCH_RADIUS_KM
    density_override_t_per_m3: Optional[float] = None


def validate_inputs(inp: Inputs) -> dict:
    """Check inputs against the reference tables. Returns the looked-up parameters."""
    materials = load_materials()
    factors = load_emission_factors()
    if inp.material_id not in materials.index:
        raise PipelineError(f"Unknown material '{inp.material_id}'. Options: {list(materials.index)}")
    if inp.transport_mode not in factors.index:
        raise PipelineError(f"Unknown transport mode '{inp.transport_mode}'. Options: {list(factors.index)}")
    if inp.annual_volume_m3 <= 0:
        raise PipelineError("Annual volume must be greater than 0 m³.")
    if not inp.workshop_location.strip() or not inp.current_supplier_location.strip():
        raise PipelineError("Please enter both the workshop location and the current supplier location.")

    density = inp.density_override_t_per_m3 or float(materials.loc[inp.material_id, "density_t_per_m3"])
    return {
        "material_label": materials.loc[inp.material_id, "label"],
        "density_t_per_m3": density,
        "annual_tonnes": emissions.annual_tonnes(inp.annual_volume_m3, density),
        "g_per_tkm": float(factors.loc[inp.transport_mode, "g_co2e_per_tkm"]),
        "transport_label": factors.loc[inp.transport_mode, "label"],
    }


# ============================================================================
# STEP 2 – Data from the web
# ============================================================================
@dataclass
class WebData:
    workshop: Location
    current_supplier: Location
    candidates: pd.DataFrame          # regional sawmills with road_km, nearest first
    distance_method: str
    warnings: List[str] = field(default_factory=list)


def collect_web_data(inp: Inputs, api_key: str = "") -> WebData:
    """Geocode both locations, find regional sawmills (OSM + own list), get truck road km."""
    warnings: List[str] = []
    if not api_key:
        warnings.append("No openrouteservice key: distances are estimated (straight line x 1.3).")

    workshop = geocode(inp.workshop_location, api_key)
    if workshop is None:
        raise PipelineError(f"Could not find the workshop location '{inp.workshop_location}'.")
    current = geocode(inp.current_supplier_location, api_key)
    if current is None:
        raise PipelineError(f"Could not find the supplier location '{inp.current_supplier_location}'.")

    candidates, err = find_regional_sawmills(workshop.lat, workshop.lon, inp.search_radius_km, api_key)
    if err:
        warnings.append(f"OpenStreetMap query failed ({err}); only your own supplier list is used.")

    method = "-"
    if not candidates.empty:
        candidates = candidates.head(config.MAX_CANDIDATES).copy()
        km, method = truck_distances(workshop.latlon, list(zip(candidates["lat"], candidates["lon"])), api_key)
        candidates["road_km"] = km
        candidates = candidates.sort_values("road_km").reset_index(drop=True)
    else:
        warnings.append(
            f"No sawmills found within {inp.search_radius_km:.0f} km. Increase the radius "
            "or add suppliers to data/inputs/regional_suppliers.csv."
        )
    return WebData(workshop, current, candidates, method, warnings)


# ============================================================================
# STEP 3 – Minimum result
# ============================================================================
@dataclass
class SupplierResult:
    role: str                 # "Current supplier" | "Regional alternative"
    name: str
    location: str
    lat: float
    lon: float
    route: Route
    price_eur_per_m3: float
    tonne_km: float
    co2_t_per_year: float
    co2_cost_market_eur: float
    co2_cost_climate_eur: float
    material_cost_eur: float

    @property
    def total_incl_climate_cost_eur(self) -> float:
        return self.material_cost_eur + self.co2_cost_climate_eur


@dataclass
class ComparisonResult:
    inputs: Inputs
    params: dict
    current: SupplierResult
    regional: SupplierResult
    market_price_eur_per_t: float
    climate_cost_eur_per_t: float

    @property
    def km_saved(self) -> float:
        return self.current.route.km - self.regional.route.km

    @property
    def co2_saved_t(self) -> float:
        return self.current.co2_t_per_year - self.regional.co2_t_per_year

    @property
    def co2_saved_pct(self) -> float:
        c = self.current.co2_t_per_year
        return self.co2_saved_t / c * 100 if c else 0.0

    @property
    def break_even_market(self) -> float:
        return emissions.break_even_premium_eur_per_m3(
            self.co2_saved_t, self.market_price_eur_per_t, self.inputs.annual_volume_m3)

    @property
    def break_even_climate(self) -> float:
        return emissions.break_even_premium_eur_per_m3(
            self.co2_saved_t, self.climate_cost_eur_per_t, self.inputs.annual_volume_m3)

    @property
    def price_difference(self) -> float:
        return self.regional.price_eur_per_m3 - self.current.price_eur_per_m3

    @property
    def pays_off(self) -> bool:
        """True if the regional wood is cheaper or equal once climate costs are included."""
        return self.price_difference <= self.break_even_climate

    def to_dataframe(self) -> pd.DataFrame:
        rows = []
        for s in (self.current, self.regional):
            rows.append({
                "Role": s.role,
                "Supplier": s.name,
                "Location": s.location,
                "Road km (one way)": round(s.route.km, 1),
                "Distance method": s.route.method,
                "Tonne-km / year": round(s.tonne_km, 0),
                "CO2 t / year": round(s.co2_t_per_year, 3),
                f"CO2 cost @ {self.market_price_eur_per_t:.0f} EUR/t (today)": round(s.co2_cost_market_eur, 2),
                f"Climate cost @ {self.climate_cost_eur_per_t:.0f} EUR/t (UBA)": round(s.co2_cost_climate_eur, 2),
                "Price EUR/m3": s.price_eur_per_m3,
                "Material cost EUR / year": round(s.material_cost_eur, 2),
                "Total incl. climate cost EUR": round(s.total_incl_climate_cost_eur, 2),
            })
        return pd.DataFrame(rows)


def _supplier_result(role, name, location, lat, lon, route, price, params, inp, p_market, p_climate):
    t = params["annual_tonnes"]
    co2 = emissions.co2_tonnes(t, route.km, params["g_per_tkm"])
    return SupplierResult(
        role=role, name=name, location=location, lat=lat, lon=lon, route=route,
        price_eur_per_m3=price,
        tonne_km=emissions.tonne_km(t, route.km),
        co2_t_per_year=co2,
        co2_cost_market_eur=emissions.co2_cost_eur(co2, p_market),
        co2_cost_climate_eur=emissions.co2_cost_eur(co2, p_climate),
        material_cost_eur=price * inp.annual_volume_m3,
    )


def compare_suppliers(
    inp: Inputs,
    web: WebData,
    regional_index: int = 0,
    regional_override: Optional[Location] = None,
    api_key: str = "",
    market_price_id: str = config.DEFAULT_MARKET_PRICE_ID,
    climate_cost_id: str = config.DEFAULT_CLIMATE_COST_ID,
    market_price_eur_per_t: Optional[float] = None,
    climate_cost_eur_per_t: Optional[float] = None,
) -> ComparisonResult:
    """Current supplier vs. one regional alternative: km, CO2 per year, CO2 cost in EUR."""
    params = validate_inputs(inp)
    prices = load_co2_prices()
    p_market = market_price_eur_per_t if market_price_eur_per_t is not None else float(prices.loc[market_price_id, "eur_per_t"])
    p_climate = climate_cost_eur_per_t if climate_cost_eur_per_t is not None else float(prices.loc[climate_cost_id, "eur_per_t"])

    # Current supplier -> workshop
    cur_route = truck_route(web.current_supplier.latlon, web.workshop.latlon, api_key)
    current = _supplier_result(
        "Current supplier", inp.current_supplier_name, inp.current_supplier_location,
        web.current_supplier.lat, web.current_supplier.lon, cur_route,
        inp.current_price_eur_per_m3, params, inp, p_market, p_climate)

    # Regional alternative -> workshop
    if regional_override is not None:
        reg_name, reg_loc, reg_lat, reg_lon, reg_price_list = (
            regional_override.query, regional_override.label, regional_override.lat, regional_override.lon, None)
    else:
        if web.candidates.empty:
            raise PipelineError("No regional sawmill available. Enter one manually.")
        row = web.candidates.iloc[regional_index]
        reg_name, reg_loc = row["name"], row["city"] or row["source"]
        reg_lat, reg_lon = float(row["lat"]), float(row["lon"])
        reg_price_list = row.get("price_eur_per_m3")

    reg_price = inp.regional_price_eur_per_m3
    if reg_price is None:
        reg_price = reg_price_list if reg_price_list is not None and not pd.isna(reg_price_list) else inp.current_price_eur_per_m3

    reg_route = truck_route((reg_lat, reg_lon), web.workshop.latlon, api_key)
    regional = _supplier_result(
        "Regional alternative", reg_name, reg_loc, reg_lat, reg_lon, reg_route,
        float(reg_price), params, inp, p_market, p_climate)

    return ComparisonResult(inp, params, current, regional, p_market, p_climate)


# ============================================================================
# Full run + summary text
# ============================================================================
def run_pipeline(inp: Inputs, api_key: str = "", regional_index: int = 0) -> ComparisonResult:
    validate_inputs(inp)                       # STEP 1
    web = collect_web_data(inp, api_key)       # STEP 2
    return compare_suppliers(inp, web, regional_index, api_key=api_key)  # STEP 3


def summary_text(res: ComparisonResult) -> str:
    """Plain-English verdict used by the CLI, the app and the live demo."""
    p = res.params
    verdict = (
        "YES - the regional wood is cheaper or equal once climate costs are counted."
        if res.pays_off else
        "NOT on CO2 alone - the regional wood is still more expensive. Add the other benefits "
        "(local jobs, predictable logistics, shorter lead times) to the decision."
    )
    return (
        f"Material: {p['material_label']}, {res.inputs.annual_volume_m3:.0f} m³/year "
        f"= {p['annual_tonnes']:.1f} t/year\n"
        f"Current:  {res.current.name} - {res.current.route.km:,.0f} km - {res.current.co2_t_per_year:.2f} t CO2/year\n"
        f"Regional: {res.regional.name} - {res.regional.route.km:,.0f} km - {res.regional.co2_t_per_year:.2f} t CO2/year\n"
        f"Saving:   {res.km_saved:,.0f} km per delivery, {res.co2_saved_t:.2f} t CO2/year ({res.co2_saved_pct:.0f} %)\n"
        f"          = {res.co2_saved_t * res.market_price_eur_per_t:,.0f} EUR at today's CO2 price "
        f"({res.market_price_eur_per_t:.0f} EUR/t), "
        f"{res.co2_saved_t * res.climate_cost_eur_per_t:,.0f} EUR in climate cost "
        f"({res.climate_cost_eur_per_t:.0f} EUR/t, UBA)\n"
        f"Break-even: regional wood may cost up to {res.break_even_market:.2f} EUR/m³ more (today's CO2 price) "
        f"or {res.break_even_climate:.2f} EUR/m³ more (climate cost).\n"
        f"Actual price difference: {res.price_difference:+.2f} EUR/m³\n"
        f"Does regional pay off? {verdict}"
    )
