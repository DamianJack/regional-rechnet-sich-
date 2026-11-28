"""Command-line interface.

Examples:
    python -m woodmiles.cli compare --material spruce_fir --volume 60 \
        --workshop "Franz-Horn-Strasse 2, 97082 Würzburg" \
        --supplier "Växjö, Sweden" --supplier-price 480 --regional-price 500

    python -m woodmiles.cli batch --workshop "Würzburg" --threshold 100
"""

import argparse
import sys

import pandas as pd

from . import config, emissions
from .badge import regional_share, save_badge
from .data_loader import load_emission_factors, load_materials, load_purchases
from .geo import geocode
from .pipeline import Inputs, PipelineError, run_pipeline, summary_text
from .routing import truck_route


def cmd_compare(args) -> int:
    inp = Inputs(
        material_id=args.material,
        annual_volume_m3=args.volume,
        workshop_location=args.workshop,
        current_supplier_location=args.supplier,
        current_price_eur_per_m3=args.supplier_price,
        regional_price_eur_per_m3=args.regional_price,
        transport_mode=args.mode,
        search_radius_km=args.radius,
    )
    key = config.get_ors_api_key()
    try:
        res = run_pipeline(inp, key, regional_index=args.pick)
    except PipelineError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    print(summary_text(res))
    out = config.OUTPUT_DIR / "comparison.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    res.to_dataframe().to_csv(out, index=False)
    print(f"\nSaved table -> {out}")
    return 0


def cmd_batch(args) -> int:
    """All purchases -> road km + CO2 per line -> regional share + badge."""
    key = config.get_ors_api_key()
    purchases = load_purchases(args.purchases)
    materials = load_materials()
    g = float(load_emission_factors().loc[args.mode, "g_co2e_per_tkm"])
    workshop = geocode(args.workshop, key)
    if workshop is None:
        print(f"ERROR: workshop location '{args.workshop}' not found", file=sys.stderr)
        return 1

    rows = []
    for _, p in purchases.iterrows():
        loc = geocode(str(p["supplier_location"]), key)
        if loc is None:
            print(f"  ! skipped, location not found: {p['supplier_location']}")
            continue
        route = truck_route(loc.latlon, workshop.latlon, key)
        density = float(materials.loc[p["material_id"], "density_t_per_m3"])
        t = emissions.annual_tonnes(float(p["annual_volume_m3"]), density)
        rows.append({
            **p.to_dict(),
            "road_km": round(route.km, 1),
            "distance_method": route.method,
            "tonnes_per_year": round(t, 2),
            "co2_t_per_year": round(emissions.co2_tonnes(t, route.km, g), 3),
            "regional": route.km < args.threshold,
        })
    df = pd.DataFrame(rows)
    if df.empty:
        print("No purchases could be processed.")
        return 1
    share = regional_share(df, args.threshold)
    out_csv = config.OUTPUT_DIR / "purchases_co2.csv"
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out_csv, index=False)
    badge = save_badge(share, args.threshold, config.OUTPUT_DIR / "badge.svg", args.company)
    print(df[["material_id", "supplier_location", "annual_volume_m3", "road_km", "co2_t_per_year", "regional"]]
          .to_string(index=False))
    print(f"\nTotal transport CO2: {df['co2_t_per_year'].sum():.2f} t/year")
    print(f"Regional share: {share:.0f} % of volume from under {args.threshold:.0f} km")
    print(f"Saved -> {out_csv}\nBadge -> {badge}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="woodmiles", description="WoodMiles - Regional pays off")
    sub = ap.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("compare", help="Current supplier vs. nearest regional sawmill")
    c.add_argument("--material", default="spruce_fir")
    c.add_argument("--volume", type=float, default=60, help="m³ per year")
    c.add_argument("--workshop", required=True)
    c.add_argument("--supplier", required=True, help="current supplier location")
    c.add_argument("--supplier-price", type=float, required=True, help="EUR/m³")
    c.add_argument("--regional-price", type=float, default=None, help="EUR/m³ (offer/estimate)")
    c.add_argument("--mode", default=config.DEFAULT_TRANSPORT_MODE)
    c.add_argument("--radius", type=float, default=config.DEFAULT_SEARCH_RADIUS_KM)
    c.add_argument("--pick", type=int, default=0, help="0 = nearest regional sawmill, 1 = second nearest, ...")
    c.set_defaults(func=cmd_compare)

    b = sub.add_parser("batch", help="CO2 for all purchases + regional badge")
    b.add_argument("--workshop", required=True)
    b.add_argument("--purchases", default=str(config.PURCHASES_CSV))
    b.add_argument("--threshold", type=float, default=config.REGIONAL_THRESHOLD_KM)
    b.add_argument("--mode", default=config.DEFAULT_TRANSPORT_MODE)
    b.add_argument("--company", default="")
    b.set_defaults(func=cmd_batch)

    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
