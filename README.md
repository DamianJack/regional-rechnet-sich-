# 🌲 WoodMiles – Regional pays off

*Hyko Hackathon "AI for Sustainable Development", Würzburg, 28 Nov 2026, Topic 1 of 8*

WoodMiles shows a small carpentry workshop what switching from a distant timber supplier to a regional sawmill actually brings: **kilometres saved, CO₂ saved per year, and what that CO₂ is worth in euros.**

---

## Quick start

| Version | How to run |
|---|---|
| **Web app in Docker** (any computer) | `docker build -t woodmiles .` then `docker run -p 8080:8080 -e ORS_API_KEY=your_key woodmiles` and open **http://localhost:8080** |
| **Docker Compose** | put `ORS_API_KEY=your_key` in `.env`, then `docker compose up --build` and open **http://localhost:8080** |
| **Windows desktop app** | `./scripts/build_windows.sh` → `dist/WoodMiles-windows.zip`; unzip and double-click `WoodMiles.exe` |
| **Mac desktop app** | `./scripts/build_mac.sh` → `dist/WoodMiles.app` and `dist/WoodMiles-mac.dmg` |

All versions share the same pages (`ui/`) and the same calculations (`woodmiles/`).
Get a free openrouteservice key at https://openrouteservice.org/dev/#/signup. Without a key, distances are estimated.
How the whole app works: [docs/WoodMiles-Algorithm.md](docs/WoodMiles-Algorithm.md).

---

## 1. The task (English translation of the hackathon brief)

> **Topic 1 of 8: "Regional rechnet sich" (Regional pays off)**
>
> **Guiding question:** How could we make regional purchasing more attractive for SMEs by making its advantage visible in euros and CO₂?
>
> **Starting situation:** The carpentry workshop buys its wood internationally and decides only on quality and price. The fact that regional sourcing saves CO₂, keeps jobs in the region and makes logistics more predictable doesn't appear in any calculation.
>
> | Step | Title | What it means |
> |---|---|---|
> | **1** | **You enter** | Material, annual quantity, current supplier with location and price, location of the carpentry workshop |
> | **2** | **Data from the web** | openrouteservice for routes (free key), OpenStreetMap for sawmills, UBA emission factors |
> | **3** | **Minimum result** | Current supplier vs. regional alternative: kilometres, CO₂ per year and CO₂ costs in euros |
>
> - **Live demo at the end:** One material, two suppliers: what the switch brings and what it costs.
> - **Bonus, if time allows:** A badge for the website and quotes ("85 % from under 100 km").
> - **Not expected:** Rebuilding existing CO₂ calculators or supplier catalogues.
>
> *Hyko: Regional. Networked. Competent.*

---

## 2. The idea in one paragraph

The workshop compares suppliers only on price, so CO₂ and regional benefits stay invisible. WoodMiles puts a number on them. It takes the workshop's own purchase data, finds real sawmills nearby on OpenStreetMap, calculates real truck routes, and converts the transport into CO₂ using official German Environment Agency (UBA) factors. It then prices that CO₂ in euros. The key output is a **break-even premium**: *"The regional wood may cost up to X €/m³ more and still be the better deal."*

---

## 3. How the pipeline follows the brief

```
 STEP 1  You enter                 STEP 2  Data from the web               STEP 3  Minimum result
┌──────────────────────┐        ┌────────────────────────────────┐      ┌──────────────────────────────┐
│ material             │        │ geocode locations              │      │ current vs. regional:        │
│ annual volume (m³)   │  ───►  │   (openrouteservice/Nominatim) │ ───► │  • road km                   │
│ current supplier     │        │ find sawmills (OpenStreetMap)  │      │  • t CO₂ per year            │
│   + location + price │        │ truck road km (ORS matrix)     │      │  • CO₂ cost in € (2 prices)  │
│ workshop location    │        │ UBA emission factors (CSV)     │      │  • break-even premium €/m³   │
└──────────────────────┘        └────────────────────────────────┘      └──────────────────────────────┘
   validate_inputs()                 collect_web_data()                     compare_suppliers()
                                                                       Bonus: regional_share() + badge
```

All three functions are in [`woodmiles/pipeline.py`](woodmiles/pipeline.py). `run_pipeline()` runs them in order.

### Step 1: You enter (`validate_inputs`)
The user gives: material (e.g. spruce), annual volume in m³, current supplier location and price per m³, workshop location, and optionally a regional price (from a quote).
The step checks the inputs and looks up the **wood density** (`data/reference/materials.csv`) to convert m³ into tonnes. Emission factors are per tonne-km, so this conversion is needed.

### Step 2: Data from the web (`collect_web_data`)
| Data | Source | Module |
|---|---|---|
| Coordinates of workshop and supplier | openrouteservice geocoding (fallback: Nominatim / OSM) | `geo.py` |
| Regional sawmills within the radius | OpenStreetMap via Overpass API (`craft=sawmill`, `industrial=sawmill`, …) **plus** your own list `data/inputs/regional_suppliers.csv` | `sawmills.py` |
| Truck road distances | openrouteservice `driving-hgv`. One **matrix** call ranks all sawmills, and a **directions** call gives the route line for the map. | `routing.py` |
| Emission factors | UBA TREMOD, freight transport Germany 2024 (`data/reference/emission_factors.csv`) | `data_loader.py` |

Every API answer is cached in `data/cache/`, so the live demo keeps working even if the Wi-Fi drops.
Without an API key, distances are estimated as straight-line km × 1.3.

### Step 3: Minimum result (`compare_suppliers`)
For the current supplier and the chosen regional sawmill:

```
tonnes per year  = volume [m³] × density [t/m³]
tonne-km         = tonnes × road km
CO₂ [t/year]     = tonne-km × emission factor [g/tkm] ÷ 1,000,000
CO₂ cost [€]     = CO₂ [t] × price [€/t]
break-even [€/m³] = CO₂ saved [t] × price [€/t] ÷ volume [m³]
```

CO₂ is priced two ways:
- **Today's market price:** German national CO₂ price (BEHG), 2026 corridor **55–65 €/t**. This is what companies actually pay on fuel.
- **Real societal cost:** UBA climate cost **350 €/t** (2026, Methodenkonvention 4.0). This is the damage each tonne actually causes.

The verdict "regional pays off" is *yes* when the regional price premium is smaller than the break-even premium at the climate cost.

### Bonus: Regional badge (`badge.py`)
All purchases from `data/inputs/purchases.csv` → road km per supplier → share of volume from under 100 km → SVG badge such as **"85 % of our wood from under 100 km"**, ready for a website or a PDF quote.

---

## 4. Project structure

```
woodmiles/
├── app.py                      # Streamlit web app (English UI)
├── requirements.txt
├── .env.example                # put your ORS_API_KEY here (copy to .env)
├── woodmiles/                  # the pipeline package
│   ├── config.py               # paths, API URLs, defaults
│   ├── data_loader.py          # reads CSVs from data/
│   ├── cache.py                # file cache for API responses
│   ├── geo.py                  # geocoding + straight-line distance
│   ├── sawmills.py             # OpenStreetMap + own supplier list
│   ├── routing.py              # truck routes / distance matrix
│   ├── emissions.py            # pure formulas (tested)
│   ├── pipeline.py             # STEP 1 → 2 → 3
│   ├── badge.py                # bonus badge
│   └── cli.py                  # command-line interface
├── data/
│   ├── README.md               # what goes in each folder
│   ├── reference/              # emission factors, densities, CO₂ prices
│   ├── inputs/                 # YOUR data (templates included)
│   ├── raw/  processed/        # for later datasets
│   ├── outputs/                # results + badge.svg
│   └── cache/                  # cached API responses
└── tests/test_core.py          # offline tests for the formulas
```

---

## 5. Setup & run

```bash
# 1) install
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 2) API key (free, ~2 min): https://openrouteservice.org/dev/#/signup
cp .env.example .env        # then paste the key into .env
#    (or paste it into the app's sidebar)

# 3) web app
streamlit run app.py

# 4) command line
python -m woodmiles.cli compare --material spruce_fir --volume 60 \
    --workshop "Franz-Horn-Straße 2, 97082 Würzburg" \
    --supplier "Växjö, Sweden" --supplier-price 480 --regional-price 500

python -m woodmiles.cli batch --workshop "Würzburg" --company "Musterschreinerei GmbH"

# 5) tests (offline)
python -m pytest -q
```

### Adding your data
1. `data/inputs/purchases_template.csv` → copy to `purchases.csv` and fill in your real purchases.
2. `data/inputs/regional_suppliers_template.csv` → copy to `regional_suppliers.csv` and add sawmills you know (OSM is incomplete). Prices entered here are used in the comparison.
3. To change factors or prices, edit the CSVs in `data/reference/`. No code changes needed.

Column details: see [`data/README.md`](data/README.md).

---

## 6. Live demo script (about 3 minutes)

1. **Problem (20 s):** "This workshop buys spruce from Sweden. It decides on price only. CO₂ and regional benefits are invisible."
2. **Step 1:** Spruce, 60 m³/year, Växjö at 480 €/m³, workshop in Würzburg, regional quote 500 €/m³.
3. **Step 2:** Click *Find regional sawmills*. Real sawmills from OpenStreetMap appear with truck road distances.
4. **Step 3:** Show the four numbers (km, t CO₂, € at today's price, € at climate cost), then the map.
5. **Punchline:** the break-even line: *"Regional may cost up to X €/m³ more and still pay off."*
6. **Bonus:** Badge tab → "XX % of our wood from under 100 km".

---

## 7. Assumptions & limits (be upfront about these with the jury)
- **Transport only.** Forestry, drying and sawmill processing emissions are not included. That's a possible next step.
- UBA g/tkm values are **national averages** and already include typical load factors and empty return trips.
- Wood densities are **typical values** for air-dried sawn timber. Override them in the app if the supplier gives exact values.
- OpenStreetMap does not list every sawmill, so add known ones to `regional_suppliers.csv`.
- Transport CO₂ in euros is often small compared with the price of the wood. The tool makes this visible honestly, and it gives the workshop a fair number to weigh alongside local jobs, predictable logistics and shorter lead times.

## 8. Possible next steps
- Add embodied CO₂ of the wood itself (e.g. from ÖKOBAUDAT) for a full cradle-to-gate comparison
- AI assistant: upload a supplier invoice → extract material, quantity, price automatically
- Rail / multimodal routes for long-distance imports
- Supplier recommendations matched by material and certification (PEFC/FSC)

## 9. Sources
- UBA, *Vergleich der durchschnittlichen Emissionen einzelner Verkehrsmittel im Güterverkehr in Deutschland 2024*, TREMOD 6.71B (10/2025)
- UBA, *Handbuch Umweltkosten – Methodenkonvention 4.0* (2026), recommended climate cost
- Bundestag / BEHG: national CO₂ price corridor 55–65 €/t for 2026
- openrouteservice API (HeiGIT), OpenStreetMap contributors (ODbL), Overpass API
