from datetime import date, timedelta
from typing import Any, Dict, List
from app.ml.water_balance import compute_water_balance
from app.services.crop_kb import get_crop_info


def generate_smart_schedule(
    crop_name: str,
    growth_stage: str,
    area_acres: float,
    soil_type: str,
    irrigation_method: str,
    forecast_7d: List[Dict[str, Any]],
    recent_rain_24h_mm: float = 0.0,
    groundwater_status: str = "moderate",
    days: int = 7,
) -> Dict[str, Any]:
    crop = get_crop_info(crop_name)
    stage = (growth_stage or "vegetative").lower()
    if stage not in crop["kc_by_stage"]:
        stage = "vegetative"

    is_critical = stage in crop["critical_stages"]
    entries: List[Dict[str, Any]] = []
    carry_rain = recent_rain_24h_mm
    total_liters = 0.0
    total_flood_liters = 0.0

    for idx in range(min(days, max(len(forecast_7d), 1))):
        fc = forecast_7d[idx] if idx < len(forecast_7d) else forecast_7d[-1]
        d_str = fc.get("date") or (date.today() + timedelta(days=idx)).isoformat()
        rain = float(fc.get("rain_mm", 0.0))
        rain_prob = int(fc.get("rain_probability", 0))
        et0 = float(fc.get("et0_mm", 4.2))

        wb = compute_water_balance(
            crop_name=crop["key"],
            growth_stage=stage,
            area_acres=area_acres,
            et0_mm=et0,
            rain_today_mm=rain,
            recent_rain_24h_mm=carry_rain,
            soil_type=soil_type,
            irrigation_method=irrigation_method,
        )

        # Decision logic prioritizing crop safety
        if rain >= 8.0:
            action = "skip"
            rec_mm = 0.0
            rec_liters = 0.0
            reason = f"Significant rain forecast ({rain:.1f} mm, {rain_prob}% prob). Skip irrigation and check drainage."
        elif rain >= 3.5 and rain_prob >= 55 and not is_critical:
            action = "reassess"
            rec_mm = round(wb["gross_irrigation_mm_day"] * 0.5, 2)
            rec_liters = round(wb["daily_gross_liters"] * 0.5, 0)
            reason = f"Moderate rain likely ({rain:.1f} mm, {rain_prob}%). Check topsoil before applying reduced dose."
        elif wb["gross_irrigation_mm_day"] <= 0.5 and not is_critical:
            action = "skip"
            rec_mm = 0.0
            rec_liters = 0.0
            reason = "Crop water demand met by residual moisture / effective rainfall."
        else:
            action = "irrigate"
            rec_mm = wb["gross_irrigation_mm_day"]
            rec_liters = wb["daily_gross_liters"]
            timing = "Early morning (6–9 AM)" if irrigation_method in ("drip", "sprinkler") else "Morning or cool evening"
            if is_critical:
                reason = f"Critical '{stage}' stage ({crop['name']}). {timing} irrigation protects yield."
            elif groundwater_status in ("low", "critical"):
                reason = f"Limited water supply: apply exact {irrigation_method} dose ({timing}) to prevent stress."
            else:
                reason = f"ETc demand {wb['etc_mm_day']:.2f} mm/day. Recommended {timing} via {irrigation_method}."

        total_liters += rec_liters
        if action != "skip":
            total_flood_liters += wb["daily_baseline_flood_liters"] if action == "irrigate" else wb["daily_baseline_flood_liters"] * 0.5

        entries.append(
            {
                "date": d_str,
                "recommended_mm": round(rec_mm, 2),
                "recommended_liters": round(rec_liters, 0),
                "rain_expected_mm": round(rain, 1),
                "rain_probability": rain_prob,
                "et0_mm": round(et0, 2),
                "etc_mm": wb["etc_mm_day"],
                "action": action,
                "reason": reason,
                "status": "planned",
            }
        )
        carry_rain = rain

    savings_liters = max(0.0, total_flood_liters - total_liters)
    savings_pct = round((savings_liters / total_flood_liters) * 100.0, 1) if total_flood_liters > 0 else 0.0

    return {
        "schedule": entries,
        "weekly_total_liters": round(total_liters, 0),
        "weekly_baseline_flood_liters": round(total_flood_liters, 0),
        "weekly_savings_liters": round(savings_liters, 0),
        "weekly_savings_pct": savings_pct,
        "is_critical_stage": is_critical,
    }
