"""Bonus: 'XX % from under 100 km' badge for website and quotes."""

from html import escape
from pathlib import Path

import pandas as pd


def regional_share(purchases: pd.DataFrame, threshold_km: float, km_col: str = "road_km",
                   volume_col: str = "annual_volume_m3") -> float:
    """Share (0-100) of purchased volume that comes from closer than threshold_km."""
    total = purchases[volume_col].sum()
    if total <= 0:
        return 0.0
    regional = purchases.loc[purchases[km_col] < threshold_km, volume_col].sum()
    return float(regional / total * 100)


def badge_svg(share_pct: float, threshold_km: float, company: str = "") -> str:
    """Self-contained SVG badge (can be put on a website or into a PDF quote)."""
    sub = f"of our wood from under {threshold_km:.0f} km"
    company_line = (
        f'<text x="160" y="150" font-size="11" fill="#555" text-anchor="middle">{escape(company)}</text>'
        if company else ""
    )
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="320" height="170" viewBox="0 0 320 170">
  <rect x="4" y="4" width="312" height="162" rx="18" fill="#f1f8f1" stroke="#2e7d32" stroke-width="4"/>
  <text x="160" y="72" font-family="Helvetica, Arial, sans-serif" font-size="52" font-weight="800"
        fill="#2e7d32" text-anchor="middle">{share_pct:.0f} %</text>
  <text x="160" y="102" font-family="Helvetica, Arial, sans-serif" font-size="16" fill="#1b5e20"
        text-anchor="middle">{sub}</text>
  <text x="160" y="128" font-family="Helvetica, Arial, sans-serif" font-size="11" fill="#555"
        text-anchor="middle">WoodMiles · Regional pays off · UBA emission factors</text>
  {company_line}
</svg>"""


def save_badge(share_pct: float, threshold_km: float, path: Path, company: str = "") -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(badge_svg(share_pct, threshold_km, company), encoding="utf-8")
    return path
