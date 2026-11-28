"""Central settings: paths, API endpoints, defaults."""

import os
from pathlib import Path

try:  # optional: read ORS_API_KEY from a .env file
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

# --- Paths -----------------------------------------------------------------
ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
REFERENCE_DIR = DATA_DIR / "reference"
INPUT_DIR = DATA_DIR / "inputs"
OUTPUT_DIR = DATA_DIR / "outputs"
CACHE_DIR = DATA_DIR / "cache"

# The desktop app sets WOODMILES_HOME to a folder in the user's home, because an installed
# app can't write inside itself. Reference tables keep coming from the app's own data/ folder.
if os.environ.get("WOODMILES_HOME"):
    _home = Path(os.environ["WOODMILES_HOME"])
    INPUT_DIR, OUTPUT_DIR, CACHE_DIR = _home / "inputs", _home / "outputs", _home / "cache"

EMISSION_FACTORS_CSV = REFERENCE_DIR / "emission_factors.csv"
MATERIALS_CSV = REFERENCE_DIR / "materials.csv"
CO2_PRICES_CSV = REFERENCE_DIR / "co2_prices.csv"
PURCHASES_CSV = INPUT_DIR / "purchases.csv"
REGIONAL_SUPPLIERS_CSV = INPUT_DIR / "regional_suppliers.csv"

# --- Web APIs --------------------------------------------------------------
# api.openrouteservice.org was shut down on 2026-11-24; HeiGIT moved everything to api.heigit.org
ORS_BASE_URL = "https://api.heigit.org/openrouteservice"
ORS_GEOCODE_URL = "https://api.heigit.org/pelias/v1/search"
ORS_PROFILE = "driving-hgv"  # heavy goods vehicle (truck) routing
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]
USER_AGENT = "woodmiles-hackathon/1.0 (Hyko hackathon prototype)"
HTTP_TIMEOUT_S = 30

# --- Defaults ----------------------------------------------------------------
ROAD_DETOUR_FACTOR = 1.3          # fallback: straight-line km x 1.3 ~ road km
DEFAULT_SEARCH_RADIUS_KM = 100    # where we look for regional sawmills
MAX_CANDIDATES = 60               # sawmills sent to the routing matrix (one request)
REGIONAL_THRESHOLD_KM = 100       # "regional" = closer than this (badge)
DEFAULT_TRANSPORT_MODE = "truck_articulated"
DEFAULT_MARKET_PRICE_ID = "behg_2026_max"
DEFAULT_CLIMATE_COST_ID = "uba_climate_cost_2026"


def get_ors_api_key() -> str:
    """openrouteservice key from the environment (or .env). Empty string = offline fallback."""
    return os.environ.get("ORS_API_KEY", "").strip()
