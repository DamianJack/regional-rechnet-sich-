"""Build data/reference/emission_factors.csv from the official UBA emission factor list.

Source: UBA "Liste mit Emissionsfaktoren für die Treibhausgasbilanzierung von Organisationen",
version 2.1 (20.03.2026), licence CC0 1.0, saved in data/raw/uba_emission_factors/.

We use the freight transport rows ("Gütertransport") in kg CO2e per tonne-km, scope
"Scope 3 - Gesamt" (= well-to-wheel: fuel production + burning, incl. typical load and empty trips).

Run:  python -m woodmiles.uba_import
"""

import pandas as pd

from . import config

UBA_RAW_CSV = config.DATA_DIR / "raw" / "uba_emission_factors" / "uba_ef_list_v2.1.csv"
UBA_VERSION = "UBA EF-Liste v2.1 (20.03.2026)"
PROCESSED_CSV = config.DATA_DIR / "processed" / "uba_freight_factors_v2.1.csv"

# our mode_id -> (UBA ID, English label)
MODES = {
    "truck_articulated": ("09_32_03_011_10_1", "Truck - articulated lorry 34-40 t, diesel"),
    "truck_average": ("09_32_03_005_10_1", "Truck - average of all trucks >3.5 t"),
    "truck_articulated_electric": ("09_32_03_008_10_1", "Truck - articulated lorry, electric"),
    "truck_rigid_over_12t": ("09_32_03_013_10_1", "Truck - rigid >12 t"),
    "truck_7_5_to_12t": ("09_32_03_014_10_1", "Truck - rigid 7.5 to 12 t, diesel"),
    "truck_3_5_to_7_5t": ("09_32_03_012_10_1", "Truck - rigid <7.5 t, diesel"),
    "rail": ("09_32_03_043_10_1", "Freight rail (average)"),
    "rail_electric": ("09_32_03_042_10_1", "Freight rail, electric"),
    "inland_ship": ("09_32_03_048_10_1", "Inland waterway vessel (average)"),
}


def load_uba_list(path=UBA_RAW_CSV) -> pd.DataFrame:
    """The full UBA list (German CSV: ';' separator, ',' decimals, 1 comment line on top)."""
    return pd.read_csv(path, sep=";", decimal=",", skiprows=1, dtype={"ID": str}, encoding="utf-8")


def freight_factors(uba: pd.DataFrame) -> pd.DataFrame:
    """All freight rows in kg CO2e per tonne-km (well-to-wheel)."""
    f = uba[(uba["Level 1"] == "Gütertransport") & (uba["Scope"] == "Scope 3 - Gesamt")
            & (uba["THG"] == "kg CO2e") & (uba["Einheit"] == "tkm")].copy()
    f["g_co2e_per_tkm"] = (f["Wert"] * 1000).round(1)
    f["Bezugsjahr"] = f["Bezugsjahr"].astype("Int64")
    cols = {"ID": "uba_id", "Level 3": "mode", "Level 4": "vehicle", "Level 5": "type",
            "Bezugsjahr": "reference_year", "Quelle": "source"}
    return f.rename(columns=cols)[list(cols.values())[:4] + ["g_co2e_per_tkm", "reference_year", "source"]]


def build_reference(freight: pd.DataFrame) -> pd.DataFrame:
    by_id = freight.set_index("uba_id")
    rows = []
    for mode_id, (uba_id, label) in MODES.items():
        r = by_id.loc[uba_id]
        rows.append({
            "mode_id": mode_id,
            "label": label,
            "g_co2e_per_tkm": r["g_co2e_per_tkm"],
            "uba_id": uba_id,
            "source": f"{UBA_VERSION}, freight transport, well-to-wheel, reference year {r['reference_year']}",
        })
    return pd.DataFrame(rows)


def main() -> None:
    freight = freight_factors(load_uba_list())
    PROCESSED_CSV.parent.mkdir(parents=True, exist_ok=True)
    freight.to_csv(PROCESSED_CSV, index=False)
    ref = build_reference(freight)
    ref.to_csv(config.EMISSION_FACTORS_CSV, index=False)
    print(f"{len(freight)} freight factors -> {PROCESSED_CSV}")
    print(f"{len(ref)} transport modes  -> {config.EMISSION_FACTORS_CSV}")
    print(ref[["mode_id", "g_co2e_per_tkm", "uba_id"]].to_string(index=False))


if __name__ == "__main__":
    main()
