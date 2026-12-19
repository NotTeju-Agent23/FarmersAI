"""
Agronomically grounded FAO-56 style daily crop water-balance calculation.
Never lets an LLM invent water quantities.

Formulas:
  ETc (mm/day) = ET0 (mm/day) * Kc(crop, growth_stage)
  Effective Rainfall (mm) = 0.80 * rain_mm  (simplified USDA-SCS approximation for gentle rain)
  Net Irrigation (mm/day) = max(0, ETc - Effective Rainfall)
  Gross Irrigation (mm/day) = Net Irrigation / Irrigation Efficiency
  1 mm over 1 acre (4046.86 m²) = 4046.86 liters
"""

from typing import Dict, Any
from app.services.crop_kb import get_crop_info, IRRIGATION_EFFICIENCY, SOIL_TYPES

LITERS_PER_MM_PER_ACRE = 4046.86


def effective_rainfall_mm(rainfall_mm: float) -> float:
    rain = max(0.0, float(rainfall_mm))
    if rain < 2.0:
        return 0.0
    if rain <= 25.0:
        return round(rain * 0.80, 2)
    # Runoff increases during heavy rain events
    return round(25.0 * 0.80 + (rain - 25.0) * 0.55, 2)


def compute_water_balance(
    crop_name: str,
    growth_stage: str,
    area_acres: float,
    et0_mm: float,
    rain_today_mm: float,
    recent_rain_24h_mm: float = 0.0,
    soil_type: str = "black_cotton",
    irrigation_method: str = "drip",
) -> Dict[str, Any]:
    crop = get_crop_info(crop_name)
    stage = (growth_stage or "vegetative").lower()
    if stage not in crop["kc_by_stage"]:
        stage = "vegetative"

    kc = float(crop["kc_by_stage"][stage])
    soil = SOIL_TYPES.get((soil_type or "black_cotton").lower(), SOIL_TYPES["black_cotton"])
    eff_info = IRRIGATION_EFFICIENCY.get((irrigation_method or "drip").lower(), IRRIGATION_EFFICIENCY["drip"])
    efficiency = float(eff_info["efficiency"])

    etc_mm = round(max(0.5, float(et0_mm)) * kc, 2)
    # Credit 30% of yesterday's effective rain as soil carry-over moisture
    eff_rain = round(
        effective_rainfall_mm(rain_today_mm) + 0.30 * effective_rainfall_mm(recent_rain_24h_mm),
        2,
    )
    net_mm = round(max(0.0, etc_mm - eff_rain), 2)
    gross_mm = round(net_mm / efficiency, 2) if net_mm > 0 else 0.0

    # Baseline comparison against traditional flood irrigation (55% efficiency)
    flood_eff = float(IRRIGATION_EFFICIENCY["flood"]["efficiency"])
    baseline_flood_mm = round(net_mm / flood_eff, 2) if net_mm > 0 else 0.0
    savings_mm = round(max(0.0, baseline_flood_mm - gross_mm), 2)
    savings_pct = round((savings_mm / baseline_flood_mm) * 100.0, 1) if baseline_flood_mm > 0 else 0.0

    area = max(0.1, float(area_acres))
    gross_liters = round(gross_mm * LITERS_PER_MM_PER_ACRE * area, 0)
    baseline_liters = round(baseline_flood_mm * LITERS_PER_MM_PER_ACRE * area, 0)
    savings_liters = round(max(0.0, baseline_liters - gross_liters), 0)

    is_critical_stage = stage in crop["critical_stages"]

    return {
        "crop_key": crop["key"],
        "crop_name": crop["name"],
        "growth_stage": stage,
        "is_critical_stage": is_critical_stage,
        "kc": kc,
        "et0_mm_day": round(float(et0_mm), 2),
        "etc_mm_day": etc_mm,
        "effective_rain_mm": eff_rain,
        "net_irrigation_mm_day": net_mm,
        "gross_irrigation_mm_day": gross_mm,
        "irrigation_method": irrigation_method,
        "irrigation_efficiency": efficiency,
        "area_acres": area,
        "daily_gross_liters": gross_liters,
        "daily_baseline_flood_liters": baseline_liters,
        "daily_savings_vs_flood_liters": savings_liters,
        "potential_savings_pct_vs_flood": savings_pct,
        "soil_water_holding_mm_per_m": soil["water_holding_mm_per_m"],
        "assumptions": [
            "ETc calculated using FAO-56 formula: ETc = ET0 × Kc.",
            "Effective rainfall uses simplified runoff discounting (80% up to 25 mm, 55% above).",
            f"Irrigation efficiency assumed: {int(efficiency * 100)}% ({eff_info['label']}) vs 55% flood baseline.",
            "1 mm water depth over 1 acre equals 4,046.86 liters.",
            "Verify field moisture physically before turning pumps on/off.",
        ],
    }
