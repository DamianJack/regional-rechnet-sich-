# data/

| Folder | What goes in | Committed to git? |
|---|---|---|
| `reference/` | Fixed lookup tables the pipeline needs: emission factors (UBA), wood densities, CO₂ prices. Edit them to update values. | yes |
| `inputs/` | **Your data.** Copy the `*_template.csv` files, drop the `_template` part from the name, and fill them in. | yes (templates) |
| `raw/` | Raw downloads or exports (e.g. supplier lists, invoices) before cleaning | optional |
| `processed/` | Cleaned versions of raw data | optional |
| `outputs/` | Results written by the pipeline (CSV, badge SVG) | no |
| `cache/` | Cached API responses (geocoding, routes, OSM). This keeps the live demo working on bad Wi-Fi. | no |

## Input files

### `inputs/purchases.csv` (used by `python -m woodmiles.cli batch` and the Badge tab)
| column | meaning |
|---|---|
| `material_id` | one of the IDs in `reference/materials.csv` (e.g. `spruce_fir`, `oak`) |
| `annual_volume_m3` | how much is bought per year, in m³ |
| `supplier_name` | free text |
| `supplier_location` | town or full address, e.g. `Växjö, Sweden` |
| `price_eur_per_m3` | price delivered (frei Haus) |

### `inputs/regional_suppliers.csv` (optional)
Regional sawmills you already know about. They are added to the ones found in OpenStreetMap, which is often incomplete.
If `lat`/`lon` are empty, the `address` is geocoded automatically. `price_eur_per_m3` is used as that supplier's price in the comparison.

Rows starting with `EXAMPLE` in the templates are made-up demo values, so replace them with real data.
