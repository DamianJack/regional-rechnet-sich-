"""WoodMiles desktop app (Windows .exe and macOS .app).

A pywebview window shows the UI in ui/ (HTML/CSS/JS). The UI calls the methods of `Api`
below, which run the existing woodmiles pipeline. Run from source:  python woodmiles_desktop.py
"""

import functools
import json
import os
import shutil
import sys
import traceback
import webbrowser
from pathlib import Path


def _resource_dir() -> Path:
    """Folder that holds ui/, data/ and woodmiles/ (PyInstaller unpacks to sys._MEIPASS)."""
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))


RES = _resource_dir()
HOME = Path(os.environ.get("WOODMILES_HOME") or Path.home() / ".woodmiles")  # settings, cache, results
os.environ.setdefault("WOODMILES_HOME", str(HOME))
sys.path.insert(0, str(RES))

import pandas as pd  # noqa: E402

from woodmiles import config, emissions  # noqa: E402
from woodmiles.badge import badge_svg, regional_share  # noqa: E402
from woodmiles.data_loader import load_co2_prices, load_emission_factors, load_materials  # noqa: E402
from woodmiles.geo import geocode  # noqa: E402
from woodmiles.pipeline import (Inputs, PipelineError, collect_web_data, compare_suppliers,  # noqa: E402
                                summary_text, validate_inputs)
from woodmiles.scoring import WEIGHTS, score_sawmills  # noqa: E402
from woodmiles.routing import truck_distances, truck_route  # noqa: E402
from woodmiles.sawmills import find_regional_sawmills  # noqa: E402

SETTINGS_FILE = HOME / "settings.json"
HISTORY_FILE = HOME / "history.json"

# ---- choices for the dropdowns ---------------------------------------------------------
WORKSHOPS = [
    ("Franz-Horn-Straße 2, 97082 Würzburg", "Würzburg · Franz-Horn-Straße 2 (demo workshop)"),
    ("Würzburg, Germany", "Würzburg · city centre"),
    ("Kitzingen, Germany", "Kitzingen"),
    ("Schweinfurt, Germany", "Schweinfurt"),
    ("Aschaffenburg, Germany", "Aschaffenburg"),
    ("Bamberg, Germany", "Bamberg"),
    ("Nürnberg, Germany", "Nürnberg"),
    ("Frankfurt am Main, Germany", "Frankfurt am Main"),
    ("Stuttgart, Germany", "Stuttgart"),
    ("München, Germany", "München"),
]
SUPPLIERS = [
    ("Växjö, Sweden", "Växjö, Sweden", "Scandinavian spruce & pine"),
    ("Jönköping, Sweden", "Jönköping, Sweden", "Scandinavian spruce & pine"),
    ("Kuopio, Finland", "Kuopio, Finland", "Nordic softwood"),
    ("Riga, Latvia", "Riga, Latvia", "Baltic softwood"),
    ("Kaunas, Lithuania", "Kaunas, Lithuania", "Baltic softwood"),
    ("Poznań, Poland", "Poznań, Poland", "Pine & beech"),
    ("Białystok, Poland", "Białystok, Poland", "Pine & oak"),
    ("Brno, Czechia", "Brno, Czechia", "Spruce"),
    ("Linz, Austria", "Linz, Austria", "Alpine spruce"),
    ("Graz, Austria", "Graz, Austria", "Alpine spruce & larch"),
    ("Sebeș, Romania", "Sebeș, Romania", "Carpathian spruce"),
    ("Zagreb, Croatia", "Zagreb, Croatia", "Slavonian oak"),
    ("Bordeaux, France", "Bordeaux, France", "Maritime pine"),
]
VOLUMES = [5, 10, 15, 20, 30, 40, 50, 60, 80, 100, 150, 200, 300]
# Typical delivered prices (illustrative starting values; the user adjusts them with the slider)
DEFAULT_PRICES = {"spruce_fir": 480, "pine": 430, "larch": 650, "douglas_fir": 590,
                  "beech": 780, "oak": 1150, "ash": 900}


# ---- helpers -----------------------------------------------------------------------------
def safe(fn):
    """Every API call returns JSON; errors come back as {"error": "..."} for the UI to show."""
    @functools.wraps(fn)
    def wrapper(*a, **k):
        try:
            return fn(*a, **k)
        except PipelineError as e:
            return {"error": str(e)}
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            return {"error": f"{type(e).__name__}: {e}"}
    return wrapper


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")


def _bundled_key() -> str:
    """Key shipped with the build (defaults.json), else ORS_API_KEY from the environment/.env."""
    d = _read_json(RES / "defaults.json", {})
    return (d.get("ors_api_key") or config.get_ors_api_key() or "").strip()


def _first_run_setup() -> None:
    """Copy the bundled cache and input templates to the user's folder (demo works offline)."""
    for sub in ("cache", "inputs", "outputs"):
        (HOME / sub).mkdir(parents=True, exist_ok=True)
    for src in (RES / "data" / "cache").glob("*.json"):
        dst = HOME / "cache" / src.name
        if not dst.exists():
            shutil.copy2(src, dst)
    for src in (RES / "data" / "inputs").glob("*_template.csv"):
        dst = HOME / "inputs" / src.name
        if not dst.exists():
            shutil.copy2(src, dst)


def _path_latlon(path, max_points=700):
    """ORS [[lon, lat], ...] -> [[lat, lon], ...], thinned out so the map stays fast."""
    if not path:
        return []
    step = max(1, len(path) // max_points)
    pts = path[::step]
    if pts[-1] != path[-1]:
        pts.append(path[-1])
    return [[p[1], p[0]] for p in pts]


def _clean(v):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    return v


class Api:
    def __init__(self):
        self.window = None
        self._web = None
        self._inputs = None

    # ---------------- storage (the web version overrides these: one store per visitor) -----
    def _user_settings(self) -> dict:
        return _read_json(SETTINGS_FILE, {})

    def _store_settings(self, s: dict) -> None:
        _write_json(SETTINGS_FILE, s)

    def _history(self) -> list:
        return _read_json(HISTORY_FILE, [])

    def _store_history(self, h: list) -> None:
        _write_json(HISTORY_FILE, h)

    def _purchases_df(self) -> pd.DataFrame:
        p = HOME / "inputs" / "purchases.csv"
        return pd.read_csv(p if p.exists() else RES / "data" / "inputs" / "purchases_template.csv")

    def _store_purchases(self, df: pd.DataFrame) -> None:
        df.to_csv(HOME / "inputs" / "purchases.csv", index=False)

    # ---------------- settings -----------------------------------------------------------
    def _settings(self) -> dict:
        prices = load_co2_prices()
        s = {
            "ors_api_key": _bundled_key(),
            "market_price": float(prices.loc[config.DEFAULT_MARKET_PRICE_ID, "eur_per_t"]),
            "climate_price": float(prices.loc[config.DEFAULT_CLIMATE_COST_ID, "eur_per_t"]),
            "radius_km": config.DEFAULT_SEARCH_RADIUS_KM,
            "threshold_km": config.REGIONAL_THRESHOLD_KM,
            "transport_mode": config.DEFAULT_TRANSPORT_MODE,
        }
        s.update({k: v for k, v in self._user_settings().items() if v not in (None, "")})
        return s

    def _key(self) -> str:
        return self._settings().get("ors_api_key", "")

    @safe
    def save_settings(self, data):
        cur = dict(self._user_settings())
        for k in ("market_price", "climate_price", "radius_km", "threshold_km"):
            if k in data:
                cur[k] = float(data[k])
        if "transport_mode" in data:
            cur["transport_mode"] = data["transport_mode"]
        if "ors_api_key" in data and "•" not in data["ors_api_key"]:
            cur["ors_api_key"] = data["ors_api_key"].strip()
        self._store_settings(cur)
        return self._public_settings()

    def _public_settings(self):
        s = self._settings()
        k = s.pop("ors_api_key", "")
        s["key_set"] = bool(k)
        s["key_masked"] = (k[:6] + "••••••" + k[-4:]) if len(k) > 12 else ("••••" if k else "")
        return s

    @safe
    def test_key(self):
        loc = geocode("Würzburg, Germany", self._key())
        route = truck_route((49.7913, 9.9534), (49.66, 10.07), self._key())
        ok = "openrouteservice" in route.method
        return {"ok": ok, "geocode": loc.source if loc else "failed", "route": route.method}

    # ---------------- reference data for the dropdowns ----------------------------------
    @safe
    def get_init(self):
        m, f, p = load_materials(), load_emission_factors(), load_co2_prices()
        return {
            "materials": [{"id": i, "label": r["label"], "density": float(r["density_t_per_m3"]),
                           "note": r["note"], "price": DEFAULT_PRICES.get(i, 500)} for i, r in m.iterrows()],
            "modes": [{"id": i, "label": r["label"], "g": float(r["g_co2e_per_tkm"]),
                       "uba_id": r.get("uba_id", ""), "source": r["source"]} for i, r in f.iterrows()],
            "co2_prices": [{"id": i, "label": r["label"], "eur": float(r["eur_per_t"]), "source": r["source"]}
                           for i, r in p.iterrows()],
            "workshops": [{"value": v, "label": lab} for v, lab in WORKSHOPS],
            "suppliers": [{"value": v, "label": lab, "hint": h} for v, lab, h in SUPPLIERS],
            "volumes": VOLUMES,
            "settings": self._public_settings(),
            "history": self._history()[:8],
            "data_folder": str(HOME),
        }

    # ---------------- comparison: step "find sawmills" -----------------------------------
    def _make_inputs(self, d) -> Inputs:
        s = self._settings()
        return Inputs(
            material_id=d["material_id"],
            annual_volume_m3=float(d["volume"]),
            workshop_location=d["workshop"],
            current_supplier_location=d["supplier"],
            current_price_eur_per_m3=float(d["current_price"]),
            regional_price_eur_per_m3=float(d["regional_price"]) if d.get("regional_price") not in (None, "") else None,
            current_supplier_name=d.get("supplier_name") or f"Supplier in {d['supplier'].split(',')[0]}",
            transport_mode=d.get("transport_mode") or s["transport_mode"],
            search_radius_km=float(d.get("radius_km") or s["radius_km"]),
        )

    @safe
    def find_sawmills(self, d):
        inp = self._make_inputs(d)
        web = collect_web_data(inp, self._key())
        self._web, self._inputs = web, inp
        c = web.candidates
        mills = [] if c.empty else [{
            "i": i, "name": r["name"], "city": r["city"] or "", "lat": float(r["lat"]), "lon": float(r["lon"]),
            "road_km": round(float(r["road_km"]), 1), "straight_km": round(float(r["straight_km"]), 1),
            "website": _clean(r["website"]) or "", "source": r["source"], "osm_url": _clean(r["osm_url"]) or "",
            "price": _clean(r["price_eur_per_m3"]),
        } for i, r in c.iterrows()]
        mills = self._score(inp, mills)
        return {
            "workshop": {"label": web.workshop.label, "lat": web.workshop.lat, "lon": web.workshop.lon},
            "supplier": {"label": web.current_supplier.label, "lat": web.current_supplier.lat,
                         "lon": web.current_supplier.lon},
            "sawmills": mills, "method": web.distance_method, "warnings": web.warnings,
            "weights": WEIGHTS,
        }

    def _score(self, inp: Inputs, mills: list) -> list:
        """WoodMiles score (0-100) and rank for every sawmill, from this comparison's numbers."""
        if not mills:
            return []
        params = validate_inputs(inp)
        cur = truck_route(self._web.current_supplier.latlon, self._web.workshop.latlon, self._key())
        s = self._settings()
        return score_sawmills(
            mills, current_km=cur.km, tonnes=params["annual_tonnes"], g_per_tkm=params["g_per_tkm"],
            volume_m3=inp.annual_volume_m3, current_price=inp.current_price_eur_per_m3,
            regional_price=inp.regional_price_eur_per_m3 if inp.regional_price_eur_per_m3 is not None
            else inp.current_price_eur_per_m3,
            climate_eur_per_t=float(s["climate_price"]), radius_km=inp.search_radius_km)

    # ---------------- comparison: result ------------------------------------------------
    @safe
    def compare(self, d, sawmill_index=0, custom_location=""):
        if self._web is None:
            raise PipelineError("Search for sawmills first.")
        inp = self._make_inputs(d)
        s = self._settings()
        override = None
        if custom_location:
            override = geocode(custom_location, self._key())
            if override is None:
                raise PipelineError(f"Could not find '{custom_location}'.")
        res = compare_suppliers(inp, self._web, regional_index=int(sawmill_index), regional_override=override,
                                api_key=self._key(), market_price_eur_per_t=float(s["market_price"]),
                                climate_cost_eur_per_t=float(s["climate_price"]))

        def sup(x):
            return {"name": x.name, "location": x.location, "lat": x.lat, "lon": x.lon,
                    "km": x.route.km, "method": x.route.method, "path": _path_latlon(x.route.path),
                    "tonne_km": x.tonne_km, "co2": x.co2_t_per_year, "co2_market": x.co2_cost_market_eur,
                    "co2_climate": x.co2_cost_climate_eur, "price": x.price_eur_per_m3,
                    "material_cost": x.material_cost_eur, "total": x.total_incl_climate_cost_eur}

        out = {
            "material": res.params["material_label"], "material_id": inp.material_id,
            "volume": inp.annual_volume_m3, "tonnes": res.params["annual_tonnes"],
            "density": res.params["density_t_per_m3"], "g_per_tkm": res.params["g_per_tkm"],
            "transport": res.params["transport_label"],
            "workshop": {"label": self._web.workshop.label, "lat": self._web.workshop.lat,
                         "lon": self._web.workshop.lon},
            "current": sup(res.current), "regional": sup(res.regional),
            "km_saved": res.km_saved, "co2_saved": res.co2_saved_t, "co2_saved_pct": res.co2_saved_pct,
            "saved_market": res.co2_saved_t * res.market_price_eur_per_t,
            "saved_climate": res.co2_saved_t * res.climate_cost_eur_per_t,
            "break_even_market": res.break_even_market, "break_even_climate": res.break_even_climate,
            "price_difference": res.price_difference, "pays_off": res.pays_off,
            "p_market": res.market_price_eur_per_t, "p_climate": res.climate_cost_eur_per_t,
            "summary": summary_text(res), "csv": res.to_dataframe().to_csv(index=False),
        }
        out["score"] = self._result_score(inp, int(sawmill_index), res, override is not None)
        self._remember(out)
        return out

    def _result_score(self, inp, index, res, custom):
        """Score and rank of the chosen sawmill among all candidates, for the result page."""
        c = self._web.candidates
        mills = [] if c.empty else [{"i": i, "name": r["name"], "lat": float(r["lat"]), "lon": float(r["lon"]),
                                     "road_km": float(r["road_km"]), "website": _clean(r["website"]) or "",
                                     "source": r["source"]} for i, r in c.iterrows()]
        if custom:
            mills.append({"i": "custom", "name": res.regional.name, "lat": res.regional.lat,
                          "lon": res.regional.lon, "road_km": res.regional.route.km, "website": "",
                          "source": "Own list"})
        ranked = self._score(inp, mills)
        chosen = next((m for m in ranked if m["i"] == ("custom" if custom else index)), None)
        if chosen is None:
            return None
        return {"score": chosen["score"], "rank": chosen["rank"], "total": len(ranked), "parts": chosen["parts"],
                "net": chosen["net_eur_per_m3"], "weights": WEIGHTS,
                "best": {"name": ranked[0]["name"], "score": ranked[0]["score"], "i": ranked[0]["i"]},
                "points": [{"lat": m["lat"], "lon": m["lon"], "score": m["score"], "name": m["name"],
                            "chosen": m is chosen} for m in ranked]}

    def _remember(self, r):
        hist = self._history()
        entry = {"material": r["material"], "volume": r["volume"], "from": r["current"]["location"],
                 "regional": r["regional"]["name"], "co2_saved": round(r["co2_saved"], 2),
                 "pays_off": r["pays_off"], "break_even": round(r["break_even_climate"], 2),
                 "price_difference": round(r["price_difference"], 2),
                 "when": pd.Timestamp.now().strftime("%d %b %Y, %H:%M")}
        self._store_history(([entry] + hist)[:20])

    @safe
    def clear_history(self):
        self._store_history([])
        return {"ok": True}

    # ---------------- sawmill explorer page -----------------------------------------------
    @safe
    def explore(self, workshop, radius_km):
        key = self._key()
        ws = geocode(workshop, key)
        if ws is None:
            raise PipelineError(f"Could not find '{workshop}'.")
        df, err = find_regional_sawmills(ws.lat, ws.lon, float(radius_km), key)
        mills = []
        if not df.empty:
            top = df.head(config.MAX_CANDIDATES).copy()
            km, method = truck_distances(ws.latlon, list(zip(top["lat"], top["lon"])), key)
            road = dict(zip(top.index, km))
            for i, r in df.iterrows():
                mills.append({"name": r["name"], "city": r["city"] or "", "lat": float(r["lat"]),
                              "lon": float(r["lon"]), "straight_km": round(float(r["straight_km"]), 1),
                              "road_km": round(float(road[i]), 1) if i in road else None,
                              "website": _clean(r["website"]) or "", "osm_url": _clean(r["osm_url"]) or "",
                              "source": r["source"]})
        # nearest by truck first; the ones without a road distance follow by straight-line distance
        mills.sort(key=lambda m: (m["road_km"] is None, m["road_km"] or m["straight_km"]))
        return {"workshop": {"label": ws.label, "lat": ws.lat, "lon": ws.lon}, "sawmills": mills,
                "warning": f"OpenStreetMap query failed ({err})" if err else ""}

    # ---------------- badge page ---------------------------------------------------------
    @safe
    def get_purchases(self):
        df = self._purchases_df()
        return [{"material_id": r["material_id"], "volume": float(r["annual_volume_m3"]),
                 "supplier": r["supplier_location"], "name": r.get("supplier_name", ""),
                 "price": float(r["price_eur_per_m3"])} for _, r in df.iterrows()]

    @safe
    def run_badge(self, rows, workshop, threshold_km, company=""):
        key, s = self._key(), self._settings()
        materials = load_materials()
        g = float(load_emission_factors().loc[s["transport_mode"], "g_co2e_per_tkm"])
        ws = geocode(workshop, key)
        if ws is None:
            raise PipelineError(f"Could not find '{workshop}'.")
        out, skipped = [], []
        for r in rows:
            loc = geocode(str(r["supplier"]), key)
            if loc is None:
                skipped.append(r["supplier"])
                continue
            route = truck_route(loc.latlon, ws.latlon, key)
            dens = float(materials.loc[r["material_id"], "density_t_per_m3"])
            t = emissions.annual_tonnes(float(r["volume"]), dens)
            out.append({**r, "material": materials.loc[r["material_id"], "label"], "road_km": round(route.km, 1),
                        "co2": round(emissions.co2_tonnes(t, route.km, g), 3),
                        "regional": route.km < float(threshold_km)})
        self._store_purchases(pd.DataFrame([{"material_id": r["material_id"], "annual_volume_m3": r["volume"],
                                             "supplier_name": r.get("name", ""), "supplier_location": r["supplier"],
                                             "price_eur_per_m3": r["price"]} for r in rows]))
        if not out:
            raise PipelineError("None of the supplier locations could be found.")
        df = pd.DataFrame([{"annual_volume_m3": r["volume"], "road_km": r["road_km"]} for r in out])
        share = regional_share(df, float(threshold_km))
        return {"rows": out, "skipped": skipped, "share": share, "total_co2": sum(r["co2"] for r in out),
                "svg": badge_svg(share, float(threshold_km), company)}

    # ---------------- files & links ------------------------------------------------------
    @safe
    def save_file(self, content, filename):
        import webview
        res = self.window.create_file_dialog(webview.FileDialog.SAVE, save_filename=filename,
                                             directory=str(Path.home() / "Downloads"))
        if not res:
            return {"saved": False}
        path = res if isinstance(res, str) else res[0]
        Path(path).write_text(content, encoding="utf-8")
        return {"saved": True, "path": path}

    @safe
    def open_url(self, url):
        if url.startswith(("http://", "https://")):
            webbrowser.open(url)
        return {"ok": True}


def selftest() -> int:
    """Checks that the bundled data and libraries load (used by the build scripts)."""
    api = Api()
    init = api.get_init()
    assert "error" not in init, init
    print(f"OK: {len(init['materials'])} materials, {len(init['modes'])} transport modes, "
          f"key set: {init['settings']['key_set']}, data folder: {HOME}")
    return 0


TITLE = "WoodMiles – Regional pays off"


def _windows_icon() -> None:
    """Windows: show the WoodMiles icon in the title bar and taskbar (not Python's)."""
    import ctypes
    from ctypes import wintypes
    u32 = ctypes.windll.user32
    u32.FindWindowW.restype = wintypes.HWND
    u32.LoadImageW.restype = wintypes.HANDLE
    u32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT]
    u32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    hwnd = u32.FindWindowW(None, TITLE)
    ico = str(RES / "assets" / "icon.ico")
    if hwnd:
        for kind, size in ((1, 256), (0, 16)):          # ICON_BIG, ICON_SMALL
            h = u32.LoadImageW(None, ico, 1, size, size, 0x10)  # IMAGE_ICON, LR_LOADFROMFILE
            if h:
                u32.SendMessageW(hwnd, 0x80, kind, h)       # WM_SETICON


def main() -> int:
    _first_run_setup()
    if "--selftest" in sys.argv:
        return selftest()
    import webview
    if sys.platform == "win32":
        try:  # own taskbar group, so Windows uses our icon instead of python's
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Swiftprosys.WoodMiles")
        except Exception:  # noqa: BLE001
            pass
    api = Api()
    api.window = webview.create_window(
        TITLE, str(RES / "ui" / "index.html"), js_api=api,
        width=1320, height=860, min_size=(1080, 700), background_color="#0f2a1d",
    )
    if sys.platform == "win32":
        api.window.events.shown += lambda: _safe_call(_windows_icon)
    webview.start(http_server=True, debug="--debug" in sys.argv)
    return 0


def _safe_call(fn) -> None:
    try:
        fn()
    except Exception:  # noqa: BLE001
        traceback.print_exc()


if __name__ == "__main__":
    sys.exit(main())
