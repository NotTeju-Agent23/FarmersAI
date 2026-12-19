import json
from typing import Any, Dict, List, Optional
import joblib
import numpy as np
from app.ml.train_model import MODEL_PATH, METRICS_PATH, train_and_save
from app.ml.water_balance import compute_water_balance
from app.services.crop_kb import get_crop_info, SOIL_TYPES

_bundle: Optional[dict] = None
_metrics: Optional[dict] = None


def ensure_model_loaded() -> dict:
    global _bundle, _metrics
    if _bundle is None:
        if not MODEL_PATH.exists() or not METRICS_PATH.exists():
            _metrics = train_and_save()
        else:
            _metrics = json.loads(METRICS_PATH.read_text(encoding="utf-8"))
        _bundle = joblib.load(MODEL_PATH)
    return _bundle


def get_model_info() -> Dict[str, Any]:
    ensure_model_loaded()
    return _metrics or {}


def predict_irrigation(
    crop_name: str,
    growth_stage: str,
    area_acres: float,
    soil_type: str,
    irrigation_method: str,
    temp_c: float,
    humidity_pct: float,
    recent_rain_24h_mm: float,
    expected_rain_24h_mm: float,
    et0_mm: float,
    days_since_last_irrigation: int = 4,
    measured_soil_moisture: Optional[float] = None,
    groundwater_status: str = "moderate",
) -> Dict[str, Any]:
    bundle = ensure_model_loaded()
    model = bundle["model"]
    classes = list(bundle["classes"])

    crop = get_crop_info(crop_name)
    stage = (growth_stage or "vegetative").lower()
    if stage not in crop["kc_by_stage"]:
        stage = "vegetative"
    kc = float(crop["kc_by_stage"][stage])
    is_critical = 1 if stage in crop["critical_stages"] else 0

    soil = SOIL_TYPES.get((soil_type or "black_cotton").lower(), SOIL_TYPES["black_cotton"])
    soil_whc = float(soil["water_holding_mm_per_m"])
    has_measured = 1 if measured_soil_moisture is not None else 0
    moisture_val = float(measured_soil_moisture) if measured_soil_moisture is not None else 50.0

    features = np.array(
        [[
            kc,
            is_critical,
            soil_whc,
            moisture_val,
            has_measured,
            float(temp_c),
            float(humidity_pct),
            float(recent_rain_24h_mm),
            float(expected_rain_24h_mm),
            float(et0_mm),
            float(days_since_last_irrigation),
        ]]
    )

    proba = model.predict_proba(features)[0]
    best_idx = int(np.argmax(proba))
    recommendation = classes[best_idx]
    confidence = round(float(proba[best_idx]), 3)
    prob_map = {cls: round(float(p), 3) for cls, p in zip(classes, proba)}

    wb = compute_water_balance(
        crop_name=crop["key"],
        growth_stage=stage,
        area_acres=area_acres,
        et0_mm=et0_mm,
        rain_today_mm=expected_rain_24h_mm,
        recent_rain_24h_mm=recent_rain_24h_mm,
        soil_type=soil_type,
        irrigation_method=irrigation_method,
    )

    # Crop-safety guardrail: never withhold essential water at critical stage if dry
    guardrail_applied = False
    if (
        is_critical
        and recommendation == "No"
        and expected_rain_24h_mm < 5.0
        and recent_rain_24h_mm < 8.0
        and (measured_soil_moisture is None or measured_soil_moisture < 55)
    ):
        recommendation = "Reassess"
        guardrail_applied = True

    factors: List[Dict[str, str]] = []
    if is_critical:
        factors.append({
            "factor": "Critical Growth Stage",
            "impact": "high",
            "detail": f"{crop['name']} is in '{stage}' stage — moisture deficit risks yield loss.",
        })
    if expected_rain_24h_mm >= 5.0:
        factors.append({
            "factor": "Forecast Rainfall",
            "impact": "delay",
            "detail": f"{expected_rain_24h_mm:.1f} mm rain expected in next 24h; reduces irrigation urgency.",
        })
    if recent_rain_24h_mm >= 5.0:
        factors.append({
            "factor": "Recent Rainfall",
            "impact": "delay",
            "detail": f"{recent_rain_24h_mm:.1f} mm rain recorded recently; partial soil carry-over credited.",
        })
    factors.append({
        "factor": "Evapotranspiration (ETc)",
        "impact": "high" if wb["etc_mm_day"] >= 4.5 else "moderate",
        "detail": f"ET0 ({et0_mm:.2f} mm) × Kc ({kc:.2f}) = {wb['etc_mm_day']:.2f} mm/day crop demand.",
    })
    factors.append({
        "factor": "Soil Water Retention",
        "impact": "moderate",
        "detail": f"{soil['label']} (~{int(soil_whc)} mm/m holding capacity). {soil['infiltration_note']}",
    })
    if measured_soil_moisture is not None:
        factors.append({
            "factor": "Farmer-Measured Soil Moisture",
            "impact": "high",
            "detail": f"Reported field moisture: {measured_soil_moisture:.0f}%.",
        })
    else:
        factors.append({
            "factor": "No Field Sensor Reading",
            "impact": "info",
            "detail": "Recommendation uses weather & soil-type model only; check topsoil physically.",
        })
    if groundwater_status in ("low", "critical"):
        factors.append({
            "factor": "Limited Water Availability",
            "impact": "caution",
            "detail": f"Farmer reported '{groundwater_status}' water supply — apply water efficiently (early AM).",
        })

    return {
        "recommendation": recommendation,
        "confidence": confidence,
        "class_probabilities": prob_map,
        "crop_safety_guardrail_applied": guardrail_applied,
        "important_factors": factors,
        "water_balance": wb,
        "model_source": "RandomForestClassifier trained on synthetic FAO-56 dataset",
    }
