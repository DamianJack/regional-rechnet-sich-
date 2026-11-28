"""WoodMiles – Regional pays off (Streamlit UI).

Run:  streamlit run app.py
"""

import math

import pandas as pd
import pydeck as pdk
import streamlit as st

from woodmiles import config
from woodmiles.badge import badge_svg, regional_share
from woodmiles.data_loader import load_co2_prices, load_emission_factors, load_materials, load_purchases
from woodmiles.emissions import annual_tonnes, co2_tonnes
from woodmiles.geo import geocode, haversine_km
from woodmiles.pipeline import (Inputs, PipelineError, collect_web_data, compare_suppliers,
                                summary_text, validate_inputs)
from woodmiles.routing import truck_route

st.set_page_config(page_title="WoodMiles – Regional pays off", page_icon="🌲", layout="wide")

materials = load_materials()
factors = load_emission_factors()
prices = load_co2_prices()


def fmt(x, d=0):
    return f"{x:,.{d}f}"


# ---------------------------------------------------------------------------
# Sidebar – settings & assumptions
# ---------------------------------------------------------------------------
with st.sidebar:
    st.header("⚙️ Settings")
    api_key = st.text_input(
        "openrouteservice API key", value=config.get_ors_api_key(), type="password",
        help="Free at openrouteservice.org. Without a key, distances are estimated (straight line × 1.3).",
    )
    mode = st.selectbox(
        "Transport mode (UBA emission factor)", list(factors.index),
        format_func=lambda m: f"{factors.loc[m, 'label']} – {factors.loc[m, 'g_co2e_per_tkm']} g/tkm",
    )
    p_market = st.number_input(
        "CO₂ price today (BEHG), €/t", value=float(prices.loc[config.DEFAULT_MARKET_PRICE_ID, "eur_per_t"]), step=5.0)
    p_climate = st.number_input(
        "Climate cost (UBA), €/t", value=float(prices.loc[config.DEFAULT_CLIMATE_COST_ID, "eur_per_t"]), step=10.0)
    radius = st.slider("Search radius for regional sawmills (km)", 20, 200, int(config.DEFAULT_SEARCH_RADIUS_KM), 10)
    st.caption(
        "Sources: UBA TREMOD 6.71B (freight 2024) · BEHG price corridor 2026 (55–65 €/t) · "
        "UBA Methodenkonvention 4.0 (climate cost 2026). Wood densities are typical values."
    )

st.title("🌲 WoodMiles – Regional pays off")
st.markdown(
    "**How could we make regional purchasing more attractive for SMEs by showing its advantage "
    "in euros and CO₂?**  \nCurrent supplier vs. regional sawmill, using real truck routes and official UBA emission factors."
)

tab_compare, tab_badge, tab_about = st.tabs(["📊 Supplier comparison", "🏅 Regional badge (bonus)", "ℹ️ How it works"])

# ===========================================================================
# Tab 1 – Comparison (Step 1 -> 2 -> 3)
# ===========================================================================
with tab_compare:
    st.subheader("Step 1 · You enter")
    c1, c2, c3 = st.columns(3)
    with c1:
        material_id = st.selectbox("Material", list(materials.index), format_func=lambda m: materials.loc[m, "label"])
        density = st.number_input("Density (t/m³)", value=float(materials.loc[material_id, "density_t_per_m3"]),
                                  step=0.01, format="%.2f")
        volume = st.number_input("Annual volume (m³)", value=60.0, min_value=1.0, step=5.0)
    with c2:
        workshop_addr = st.text_input("Carpentry workshop location", "Franz-Horn-Straße 2, 97082 Würzburg")
        cur_name = st.text_input("Current supplier – name", "Current supplier (Sweden)")
        cur_addr = st.text_input("Current supplier – location", "Växjö, Sweden")
    with c3:
        cur_price = st.number_input("Current price (€/m³, delivered)", value=480.0, step=10.0)
        reg_price = st.number_input("Regional price (€/m³, offer or estimate)", value=495.0, step=10.0)
        st.caption("Tip: use a real quote from the regional sawmill.")

    inp = Inputs(
        material_id=material_id, annual_volume_m3=volume, workshop_location=workshop_addr,
        current_supplier_location=cur_addr, current_price_eur_per_m3=cur_price,
        regional_price_eur_per_m3=reg_price, current_supplier_name=cur_name,
        transport_mode=mode, search_radius_km=radius, density_override_t_per_m3=density,
    )

    if st.button("🔎 Find regional sawmills & calculate", type="primary"):
        try:
            validate_inputs(inp)
            with st.spinner("Geocoding, searching OpenStreetMap, routing trucks …"):
                st.session_state["web"] = collect_web_data(inp, api_key)
                st.session_state["web_key"] = (workshop_addr, cur_addr, radius)
        except PipelineError as e:
            st.error(str(e))
            st.session_state.pop("web", None)

    web = st.session_state.get("web")
    if web is not None and st.session_state.get("web_key") != (workshop_addr, cur_addr, radius):
        st.info("Locations or radius changed – click the button again to refresh.")
    if web is not None:
        st.subheader("Step 2 · Data from the web")
        for w in web.warnings:
            st.warning(w)
        cands = web.candidates
        if not cands.empty:
            st.markdown(f"**{len(cands)} regional sawmills found** · distances: {web.distance_method}")
            st.dataframe(
                cands[["name", "city", "road_km", "straight_km", "source", "website", "osm_url"]],
                hide_index=True, width="stretch",
                column_config={
                    "road_km": st.column_config.NumberColumn("Road km", format="%.0f"),
                    "straight_km": st.column_config.NumberColumn("Straight-line km", format="%.0f"),
                    "website": st.column_config.LinkColumn("Website"),
                    "osm_url": st.column_config.LinkColumn("OSM", display_text="map"),
                },
            )

        options = [f"{r['name']} ({r['city'] or r['source']}, {r['road_km']:.0f} km)" for _, r in cands.iterrows()]
        options.append("✏️ Enter my own regional supplier")
        choice = st.selectbox("Regional alternative to compare", options)
        override = None
        if choice.startswith("✏️"):
            own = st.text_input("Location of the regional supplier", "Ochsenfurt, Germany")
            override = geocode(own, api_key)
            if override is None:
                st.error("Location not found.")
                st.stop()

        try:
            res = compare_suppliers(
                inp, web, regional_index=0 if override else options.index(choice),
                regional_override=override, api_key=api_key,
                market_price_eur_per_t=p_market, climate_cost_eur_per_t=p_climate,
            )
        except PipelineError as e:
            st.error(str(e))
            st.stop()

        # -------------------------------------------------------------------
        st.subheader("Step 3 · Result")
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Km saved per delivery", f"{fmt(res.km_saved)} km",
                  f"{fmt(res.regional.route.km)} instead of {fmt(res.current.route.km)} km", delta_color="off")
        m2.metric("CO₂ saved per year", f"{res.co2_saved_t:.2f} t", f"-{res.co2_saved_pct:.0f} %")
        m3.metric(f"CO₂ cost saved (today, {p_market:.0f} €/t)", f"{fmt(res.co2_saved_t * p_market)} €")
        m4.metric(f"Climate cost saved (UBA, {p_climate:.0f} €/t)", f"{fmt(res.co2_saved_t * p_climate)} €")

        st.dataframe(res.to_dataframe(), hide_index=True, width="stretch")

        st.markdown("#### 💡 Does regional pay off?")
        verdict = ("✅ **Yes**: regional is cheaper or equal once climate costs are included."
                   if res.pays_off else
                   "⚠️ **Not on CO₂ alone**: also weigh local jobs, predictable logistics and shorter lead times.")
        st.markdown(
            f"- Switching saves **{res.co2_saved_t:.2f} t CO₂ per year** "
            f"({res.params['annual_tonnes']:.1f} t wood × {fmt(res.km_saved)} km less × "
            f"{res.params['g_per_tkm']:.0f} g/tkm).\n"
            f"- The regional wood may cost **up to {res.break_even_market:.2f} €/m³ more** at today's CO₂ price, "
            f"or **{res.break_even_climate:.2f} €/m³ more** counting the full climate cost.\n"
            f"- Actual price difference: **{res.price_difference:+.2f} €/m³** → {verdict}"
        )

        cc1, cc2 = st.columns([1, 2])
        with cc1:
            chart = pd.DataFrame({"Supplier": ["Current", "Regional"],
                                  "CO₂ t / year": [res.current.co2_t_per_year, res.regional.co2_t_per_year]}
                                 ).set_index("Supplier")
            st.bar_chart(chart, horizontal=True, height=220)
            st.caption(f"Current route: {res.current.route.method} · Regional route: {res.regional.route.method}")
        with cc2:
            ws, cur = web.workshop, web.current_supplier
            points = pd.DataFrame([
                {"lat": ws.lat, "lon": ws.lon, "c": [30, 30, 30], "n": "Carpentry workshop"},
                {"lat": cur.lat, "lon": cur.lon, "c": [220, 80, 60], "n": f"Current: {res.current.name}"},
                {"lat": res.regional.lat, "lon": res.regional.lon, "c": [40, 160, 80], "n": f"Regional: {res.regional.name}"},
            ])
            span = max(haversine_km(ws.lat, ws.lon, cur.lat, cur.lon), 1)
            st.pydeck_chart(pdk.Deck(
                layers=[
                    pdk.Layer("PathLayer", data=[{"path": res.current.route.path}], get_path="path",
                              get_color=[220, 80, 60], width_min_pixels=3),
                    pdk.Layer("PathLayer", data=[{"path": res.regional.route.path}], get_path="path",
                              get_color=[40, 160, 80], width_min_pixels=4),
                    pdk.Layer("ScatterplotLayer", data=points, get_position="[lon, lat]", get_fill_color="c",
                              get_radius=6000, radius_min_pixels=6, pickable=True),
                ],
                initial_view_state=pdk.ViewState(latitude=(ws.lat + cur.lat) / 2, longitude=(ws.lon + cur.lon) / 2,
                                                 zoom=max(3, 8 - math.log2(span / 50))),
                tooltip={"text": "{n}"}, map_style=None,
            ), height=380)

        d1, d2 = st.columns(2)
        d1.download_button("⬇️ Result table (CSV)", res.to_dataframe().to_csv(index=False).encode("utf-8"),
                           "woodmiles_comparison.csv", "text/csv")
        d2.download_button("⬇️ Summary (TXT)", summary_text(res).encode("utf-8"), "woodmiles_summary.txt", "text/plain")

# ===========================================================================
# Tab 2 – Badge (bonus)
# ===========================================================================
with tab_badge:
    st.markdown("Enter all wood purchases → share bought from under X km → badge for your website and quotes.")
    threshold = st.slider("Regional = closer than … km", 25, 300, int(config.REGIONAL_THRESHOLD_KM), 25)
    company = st.text_input("Company name on badge (optional)", "")
    workshop_b = st.text_input("Workshop location", "Würzburg, Germany", key="ws_badge")
    data = st.data_editor(load_purchases(), num_rows="dynamic", width="stretch")

    if st.button("Calculate distances & badge"):
        ws_loc = geocode(workshop_b, api_key)
        if ws_loc is None:
            st.error("Workshop location not found.")
        else:
            rows = []
            g = float(factors.loc[mode, "g_co2e_per_tkm"])
            with st.spinner("Routing all suppliers …"):
                for _, p in data.dropna(subset=["supplier_location"]).iterrows():
                    loc = geocode(str(p["supplier_location"]), api_key)
                    if loc is None:
                        continue
                    r = truck_route(loc.latlon, ws_loc.latlon, api_key)
                    dens = float(materials.loc[p["material_id"], "density_t_per_m3"]) \
                        if p["material_id"] in materials.index else 0.5
                    t = annual_tonnes(float(p["annual_volume_m3"]), dens)
                    rows.append({**p.to_dict(), "road_km": round(r.km), "co2_t_per_year": round(co2_tonnes(t, r.km, g), 3)})
            st.session_state["badge_df"] = pd.DataFrame(rows)

    bdf = st.session_state.get("badge_df")
    if bdf is not None and not bdf.empty:
        share = regional_share(bdf, threshold)
        st.dataframe(bdf, hide_index=True, width="stretch")
        st.metric("Total transport CO₂", f"{bdf['co2_t_per_year'].sum():.2f} t / year")
        svg = badge_svg(share, threshold, company)
        st.markdown(svg, unsafe_allow_html=True)
        st.download_button("⬇️ Badge (SVG)", svg.encode("utf-8"), "woodmiles_badge.svg", "image/svg+xml")

# ===========================================================================
# Tab 3 – Explanation
# ===========================================================================
with tab_about:
    st.markdown(
        """
**Formula**

`CO₂ [t/year] = volume [m³] × density [t/m³] × road km × emission factor [g/tkm] ÷ 1,000,000`

**Break-even premium**: how much more per m³ the regional wood may cost before the CO₂ saving is used up:

`(CO₂ saved [t] × CO₂ price [€/t]) ÷ volume [m³]`

**Data**
- *openrouteservice*: geocoding and truck (HGV) routes
- *OpenStreetMap / Overpass*: sawmills (`craft=sawmill`, `industrial=sawmill`, …) plus your own list in `data/inputs/regional_suppliers.csv`
- *UBA*: emission factors per tonne-km (TREMOD, 2024), climate cost 350 €/t (2026)
- *BEHG*: national CO₂ price corridor 2026, 55–65 €/t

**Limits**: transport emissions only (forestry and sawmill processing are not included); densities and UBA factors are averages.
"""
    )
