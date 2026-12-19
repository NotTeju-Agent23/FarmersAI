"""
Soil intelligence via ISRIC SoilGrids v2.0 REST API.
IMPORTANT: SoilGrids returns REGIONAL modeled soil estimates (250m grid),
NOT live field sensor readings or current soil moisture. Every response
carries an explicit disclaimer.
"""

from datetime import datetime, timezone
from typing import Any, Dict, Optional
import httpx
from app.config import get_settings
from app.services.cache import cache_get, cache_set
from app.services.crop_kb import SOIL_TYPES

DISCLAIMER = (
    "Regional soil estimates only (250m modeled dataset / reference table). "
    "These values do NOT represent live soil moisture or lab-tested soil health of your specific plot."
)


def _classify_texture(sand: float, clay: float) -> str:
    silt = max(0.0, 100.0 - sand - clay)
    if clay >= 40:
        return "Clay / Vertisol"
    if sand >= 65 and clay < 20:
        return "Sandy Loam"
    if clay >= 27 and sand <= 45:
        return "Clay Loam"
    if silt >= 50:
        return "Silt Loam"
    return "Loam"


def _fallback_soil(lat: float, lon: float, soil_type: Optional[str], reason: str) -> Dict[str, Any]:
    key = (soil_type or "black_cotton").lower()
    presets = {
        "black_cotton": (22.0, 48.0, 30.0, 7.6, 0.72),
        "clay": (20.0, 44.0, 36.0, 7.2, 0.85),
        "loamy": (40.0, 22.0, 38.0, 6.8, 1.05),
        "sandy_loam": (62.0, 14.0, 24.0, 6.5, 0.65),
        "red": (50.0, 25.0, 25.0, 6.2, 0.58),
        "alluvial": (38.0, 24.0, 38.0, 7.3, 0.95),
    }
    sand, clay, silt, ph, soc = presets.get(key, presets["black_cotton"])
    info = SOIL_TYPES.get(key, SOIL_TYPES["black_cotton"])
    return {
        "latitude": lat,
        "longitude": lon,
        "depth": "0–30 cm (reference profile)",
        "classification": info["label"],
        "texture": _classify_texture(sand, clay),
        "sand_pct": sand,
        "clay_pct": clay,
        "silt_pct": silt,
        "ph": ph,
        "organic_carbon_pct": soc,
        "water_holding_mm_per_m": info["water_holding_mm_per_m"],
        "infiltration_note": info["infiltration_note"],
        "is_regional_estimate": True,
        "is_simulated": True,
        "source": "ICAR Regional Soil Type Reference (SoilGrids API unavailable)",
        "warning": reason,
        "disclaimer": DISCLAIMER,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


async def fetch_soil(lat: float, lon: float, soil_type: Optional[str] = None) -> Dict[str, Any]:
    cache_key = f"soil:{round(lat, 2)}:{round(lon, 2)}"
    cached = cache_get(cache_key)
    if cached:
        return cached

    settings = get_settings()
    params = [
        ("lon", lon),
        ("lat", lat),
        ("property", "sand"),
        ("property", "clay"),
        ("property", "silt"),
        ("property", "soc"),
        ("property", "phh2o"),
        ("depth", "0-5cm"),
        ("depth", "5-15cm"),
        ("depth", "15-30cm"),
        ("value", "mean"),
    ]

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(settings.soilgrids_url, params=params)
            resp.raise_for_status()
            data = resp.json()

        layers = data.get("properties", {}).get("layers", [])
        extracted: Dict[str, Optional[float]] = {}
        for layer in layers:
            name = layer.get("name")
            vals = []
            for d in layer.get("depths", []):
                v = d.get("values", {}).get("mean")
                if v is not None:
                    vals.append(float(v))
            if vals:
                extracted[name] = sum(vals) / len(vals)

        if not extracted or (extracted.get("sand") is None and extracted.get("clay") is None):
            return _fallback_soil(lat, lon, soil_type, "SoilGrids returned empty coverage for this coordinate.")

        # Unit conversions per SoilGrids v2 specification
        sand = round((extracted.get("sand", 350) / 10.0), 1)
        clay = round((extracted.get("clay", 300) / 10.0), 1)
        silt = round((extracted.get("silt", max(0.0, 1000 - sand * 10 - clay * 10)) / 10.0), 1)
        ph = round((extracted.get("phh2o", 70) / 10.0), 2)
        soc_pct = round((extracted.get("soc", 80) / 100.0), 2)  # dg/kg -> %

        # Approximate available water capacity from texture (mm/m)
        awc = int(round(105 + clay * 1.45 - sand * 0.25))
        awc = max(85, min(200, awc))
        texture = _classify_texture(sand, clay)

        result = {
            "latitude": round(lat, 4),
            "longitude": round(lon, 4),
            "depth": "0–30 cm mean",
            "classification": f"{texture} (SoilGrids estimate)",
            "texture": texture,
            "sand_pct": sand,
            "clay_pct": clay,
            "silt_pct": silt,
            "ph": ph,
            "organic_carbon_pct": soc_pct,
            "water_holding_mm_per_m": awc,
            "infiltration_note": (
                "Slower drainage; avoid over-irrigation." if clay >= 38 else
                "Faster drainage; prefer lighter, frequent irrigation." if sand >= 58 else
                "Balanced drainage and moisture retention."
            ),
            "is_regional_estimate": True,
            "is_simulated": False,
            "source": "ISRIC SoilGrids v2.0 REST API (250m regional model)",
            "disclaimer": DISCLAIMER,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        cache_set(cache_key, result, ttl_seconds=86400)
        return result
    except Exception as exc:
        return _fallback_soil(
            lat, lon, soil_type, f"SoilGrids request failed ({type(exc).__name__}). Showing regional reference."
        )
