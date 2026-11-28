# WoodMiles – How the app works (the whole algorithm)

*WoodMiles answers one question for a carpentry workshop:*
**"If I buy my wood from a sawmill nearby instead of far away, how much CO₂ do I save, what is it worth in euros, and is the regional wood worth its higher price?"**

---

## 1. The big picture

```
 ┌─────────────┐     ┌──────────────────────┐     ┌─────────────────────┐     ┌──────────────┐
 │  1. INPUT   │ ──► │ 2. FIND THE PLACES   │ ──► │ 3. MEASURE ROADS    │ ──► │ 4. CALCULATE │
 │ wood, m³,   │     │ addresses → map      │     │ truck km for both   │     │ CO₂, €,      │
 │ supplier,   │     │ points; sawmills     │     │ suppliers           │     │ break-even,  │
 │ prices      │     │ near the workshop    │     │                     │     │ YES / NO     │
 └─────────────┘     └──────────────────────┘     └─────────────────────┘     └──────────────┘
```

Every step is explained below with the **real demo numbers**:
spruce, 60 m³ a year, from Växjö (Sweden) at 480 €/m³, against Gebr. Vater OHG (Zellingen) at 495 €/m³, delivered to a workshop in Würzburg.

---

## 2. Step by step

### Step 1 – The user enters the facts (all from dropdowns)

| Input | Demo value | Why it matters |
|---|---|---|
| Wood type | Spruce / fir | Each wood has its own weight per m³ |
| Volume per year | 60 m³ | How much is transported |
| Workshop location | Franz-Horn-Straße 2, Würzburg | Where the wood goes |
| Current supplier | Växjö, Sweden | Where the wood comes from today |
| Current price | 480 €/m³ | |
| Regional price | 495 €/m³ | A quote from the nearby sawmill |
| Transport type | Articulated truck 34–40 t | Sets the CO₂ per tonne-km |

**Check:** the app makes sure the wood type and transport type exist in the data tables, the volume is above 0, and both locations are filled in.

**First calculation, wood → weight:**
The truck carries weight, not volume, so m³ is turned into tonnes using the wood's density (`data/reference/materials.csv`):

```
tonnes per year = volume × density
                = 60 m³ × 0.47 t/m³
                = 28.2 tonnes
```

---

### Step 2 – Find the places on the map

**2a. Address → map point (geocoding)**
Each address becomes coordinates (latitude, longitude).
1. First the app looks in its own memory (the cache folder). If it found this address before, it uses that.
2. Otherwise it asks **openrouteservice** (HeiGIT), using the API key.
3. If that fails, it asks **Nominatim** (OpenStreetMap's free search).
4. The answer is saved in the cache for next time.

**2b. Find sawmills near the workshop**
The app asks **OpenStreetMap** (through the free *Overpass* service):
*"Give me every place tagged as a sawmill within 100 km of the workshop."*

It looks for these map labels:
- `craft=sawmill` (a sawmill business)
- `industrial=sawmill` (a sawmill site)
- `man_made=works` with a wood product (a wood factory)
- `shop=timber` (a timber yard)

Then it cleans the list:
- **Drops places with no name**, because they can't be shown or contacted.
- **Removes duplicates:** the same name less than 2 km apart is the same sawmill mapped twice.
- **Adds your own sawmills** from `data/inputs/regional_suppliers.csv`, if that file exists.
- **Keeps only places inside the radius**, nearest first.

Result: about 93 named sawmills around Würzburg.

---

### Step 3 – Measure the real truck distances

**3a. Rank the sawmills (one request for all of them)**
The 25 nearest sawmills are sent to openrouteservice in **one "matrix" request**, which returns the truck road distance from the workshop to each one. The list is then sorted by road km, so the closest by road comes first.

**3b. The two routes being compared**
For the current supplier and the chosen regional sawmill, the app asks openrouteservice for the **full truck route** (`driving-hgv` = heavy goods vehicle). It returns:
- the road distance in km
- the route line, drawn on the map

| Route | Road distance |
|---|---|
| Växjö → Würzburg | **1,116 km** |
| Gebr. Vater OHG (Zellingen) → Würzburg | **17.7 km** |

**Without an API key or internet**, the app estimates instead:
```
road km ≈ straight-line km × 1.3     (roads are about 30 % longer than a straight line)
```
Straight-line km uses the *haversine* formula: the distance between two points on a globe.

---

### Step 4 – Calculate CO₂ and euros

**4a. Transport work (tonne-km)**
One tonne carried one kilometre = 1 tonne-km.
```
tonne-km = tonnes × road km
Current:   28.2 t × 1,116 km = 31,470 tkm
Regional:  28.2 t ×  17.7 km =    499 tkm
```

**4b. CO₂ per year**
The emission factor comes from the official UBA list (`data/reference/emission_factors.csv`):
**articulated truck = 100.5 g CO₂e per tonne-km.**
It already counts producing the diesel, burning it, typical loads and empty return trips.

```
CO₂ [t/year] = tonne-km × factor [g/tkm] ÷ 1,000,000      (grams → tonnes)
Current:   31,470 × 100.5 ÷ 1,000,000 = 3.16 t CO₂ / year
Regional:     499 × 100.5 ÷ 1,000,000 = 0.05 t CO₂ / year
Saved:                                  3.11 t CO₂ / year  (−98 %)
```

**4c. CO₂ in euros (two prices)**
| CO₂ price | €/t | What it means |
|---|---|---|
| Today's market price (BEHG 2026) | 65 | What companies actually pay on fuel in Germany |
| Real climate cost (UBA 2026) | 350 | The damage one tonne of CO₂ really causes |

```
CO₂ cost saved = CO₂ saved × price
Today:          3.11 t × 65 €  =   202 € per year
Climate cost:   3.11 t × 350 € = 1,089 € per year
```

**4d. Break-even premium (the key number)**
Spread the euro saving over every m³: *how much more may each m³ of regional wood cost before the CO₂ saving is used up?*
```
break-even [€/m³] = CO₂ saved [t] × CO₂ price [€/t] ÷ volume [m³]
Today's price:   3.11 × 65  ÷ 60 =  3.37 €/m³
Climate cost:    3.11 × 350 ÷ 60 = 18.16 €/m³
```

**4e. The verdict: YES or NO**
```
price difference = regional price − current price = 495 − 480 = +15 €/m³

IF price difference ≤ break-even at climate cost  →  YES, regional pays off
ELSE                                              →  NOT on CO₂ alone
```
Here **15 € ≤ 18.16 €**, so the answer is **YES – regional pays off.** ✅

The app also shows the **total cost per year including climate cost**:
```
Current:   60 × 480 € + 1,107 € climate cost = 29,907 €
Regional:  60 × 495 € +    18 € climate cost = 29,718 €   ← cheaper overall
```

---

## 3. The bonus: Regional badge

For **all** the wood a workshop buys:

```
for each purchase:
    find the supplier on the map
    get the truck km to the workshop
    CO₂ = volume × density × km × factor ÷ 1,000,000
    regional?  →  km < threshold (default 100 km)

regional share [%] = volume from regional suppliers ÷ total volume × 100
```

Demo: Växjö 60 m³ (far), Ochsenfurt 15 m³ (regional), Poznań 10 m³ (far), Gemünden 20 m³ (regional)
→ (15 + 20) ÷ 105 = **33 %** → badge: **"33 % of our wood from under 100 km"** (saved as an SVG image).

---

## 4. Where the data comes from

| Data | Source | File in the project |
|---|---|---|
| Truck / train / ship CO₂ per tonne-km | UBA emission factor list v2.1 (March 2026) | `data/raw/uba_emission_factors/` → `data/reference/emission_factors.csv` |
| Wood densities | Typical values for air-dried sawn timber | `data/reference/materials.csv` |
| CO₂ prices | BEHG 2026 corridor, UBA Methodenkonvention 4.0 | `data/reference/co2_prices.csv` |
| Sawmills | OpenStreetMap via Overpass (no key needed) | saved in the cache |
| Truck routes, geocoding | openrouteservice by HeiGIT (needs the API key) | saved in the cache |
| Map pictures | openstreetmap.de tiles | loaded live |

**Updating the UBA numbers:** put the new UBA CSV into `data/raw/uba_emission_factors/` and run
`python -m woodmiles.uba_import`. It keeps only the freight transport rows and rewrites `emission_factors.csv`.

**The cache:** every web answer is saved as a small file. Asking again gives the saved answer instantly, so the demo still works if the Wi-Fi drops.

---

## 5. How the code is organised

```
WoodMiles_final/
├── woodmiles_desktop.py     ← the desktop app: opens the window, connects buttons to the calculations
├── ui/                      ← what you see: index.html (pages), style.css (look + animations), app.js (behaviour)
├── woodmiles/               ← the "brain" (pure Python, also usable from the command line)
│   ├── pipeline.py          ← the 3 steps: validate_inputs → collect_web_data → compare_suppliers
│   ├── emissions.py         ← the formulas (tonnes, tonne-km, CO₂, €, break-even)
│   ├── geo.py               ← address → coordinates, straight-line distance
│   ├── sawmills.py          ← find and clean sawmills from OpenStreetMap
│   ├── routing.py           ← truck routes and the distance matrix
│   ├── badge.py             ← regional share and the SVG badge
│   ├── cache.py             ← saves web answers on disk
│   ├── data_loader.py       ← reads the CSV tables
│   ├── uba_import.py        ← builds the emission table from the official UBA file
│   ├── config.py            ← web addresses, folders, default values
│   └── cli.py               ← command-line version
├── data/
│   ├── reference/           ← the tables the calculations use
│   ├── raw/                 ← original downloads (UBA files, route lines)
│   ├── processed/           ← cleaned data
│   ├── inputs/              ← your own purchases and sawmills
│   └── cache/               ← saved web answers
├── scripts/                 ← build_windows.sh (→ .exe zip), build_mac.sh (→ .app / .dmg)
└── tests/                   ← automatic checks of the formulas
```

### What happens when you click a button

```
 You click "Find regional sawmills"
   app.js  ──►  woodmiles_desktop.py: find_sawmills()
                   └► pipeline.collect_web_data()
                        ├► geo.geocode(workshop), geo.geocode(supplier)
                        ├► sawmills.find_regional_sawmills()   (OpenStreetMap)
                        └► routing.truck_distances()           (one matrix request)
   app.js  ◄──  list of sawmills + map points  →  shows the list and map

 You click "Calculate result"
   app.js  ──►  woodmiles_desktop.py: compare()
                   └► pipeline.compare_suppliers()
                        ├► routing.truck_route() × 2            (full truck routes)
                        └► emissions.*                          (CO₂, €, break-even)
   app.js  ◄──  all numbers + route lines  →  verdict, charts, map, saved to history
```

The user's own data (settings, cache, results, history) is kept in the **`.woodmiles`** folder in the user's home folder, because an installed app can't write inside itself.

---

## 6. Honest limits (good to say to the jury)

- **Only transport is counted.** Cutting, drying and sawing the wood are not included.
- UBA factors and wood densities are **averages**, not the exact values for one truck or one delivery.
- **OpenStreetMap is made by volunteers.** Some sawmills are missing, so add known ones to `regional_suppliers.csv`.
- In euros, transport CO₂ is **small compared with the price of the wood**. The app shows this honestly; regional buying also brings local jobs, reliable logistics and shorter delivery times, which are not in the number.
