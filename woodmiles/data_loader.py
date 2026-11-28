"""Load reference tables and user input files from data/."""

from pathlib import Path

import pandas as pd

from . import config


def load_emission_factors(path: Path = config.EMISSION_FACTORS_CSV) -> pd.DataFrame:
    return pd.read_csv(path).set_index("mode_id")


def load_materials(path: Path = config.MATERIALS_CSV) -> pd.DataFrame:
    return pd.read_csv(path).set_index("material_id")


def load_co2_prices(path: Path = config.CO2_PRICES_CSV) -> pd.DataFrame:
    return pd.read_csv(path).set_index("price_id")


def load_purchases(path: Path = config.PURCHASES_CSV) -> pd.DataFrame:
    """Purchases list (falls back to the template so the demo always runs)."""
    if not Path(path).exists():
        path = config.INPUT_DIR / "purchases_template.csv"
    df = pd.read_csv(path)
    required = {"material_id", "annual_volume_m3", "supplier_location", "price_eur_per_m3"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"{path} is missing columns: {sorted(missing)}")
    return df


def load_regional_suppliers(path: Path = config.REGIONAL_SUPPLIERS_CSV) -> pd.DataFrame:
    """User-maintained list of known regional sawmills (optional). Empty if not provided."""
    if not Path(path).exists():
        return pd.DataFrame(columns=["name", "address", "lat", "lon", "price_eur_per_m3", "materials", "website"])
    return pd.read_csv(path)
