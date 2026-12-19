"""
Weather intelligence powered by Open-Meteo (live free API, no key required).
Falls back transparently to a clearly badged seasonal simulation snapshot
when the live API is unreachable, never pretending simulated values are live.
"""

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List
import httpx
from app.config import get_settings
from app.services.cache import cache_get, cache_set


def _build_fallback_weather(lat: float, lon: float, reason: str) -> Dict[str, Any]:
    today = datetime.now(timezone.utc).date()
    # Deterministic seasonal estimate by latitude band (clearly marked simulated)
    month = today.month
    if month in (6, 7, 8, 9):
        base_temp, base_hum, base_et0, rain_pattern = 29.5, 76, 3.8, [6.2, 2.5, 0.0, 12.0, 4.0, 0.5, 1.0]
    elif month in (3, 4, 5):
        base_temp, base_hum, base_et0, rain_pattern = 35.8, 38, 6.4, [0.0, 0.0, 0.0, 0.4, 0.0, 0.0, 0.0]
    else:
        base_temp, base_hum, base_et0, rain_pattern = 27.2, 49, 4.3, [0.0, 0.0, 1.2, 0.0, 0.0, 0.0, 0.0]

    forecast: List[Dict[str, Any]] = []
    for i in range(7):
        d = today + timedelta(days=i)
        rain = rain_pattern[i]
        forecast.append(
            {
                "date": d.isoformat(),
                "temp_max": round(base_temp + (i % 3) * 0.6, 1),
                "temp_min": round(base_temp - 9.8 + (i % 2) * 0.5, 1),
                "humidity_mean": int(min(92, max(28, base_hum + (8 if rain > 3 else -2)))),
                "rain_mm": round(rain, 1),
                "rain_probability": int(min(90, 12 + rain * 6)),
                "wind_max_kmh": round(11.5 + (i % 4) * 1.4, 1),
                "et0_mm": round(max(2.2, base_et0 - (1.0 if rain > 4 else 0.0)), 2),
            }
        )

    return {
        "latitude": lat,
        "longitude": lon,
        "current": {
            "temperature_c": round(base_temp - 1.2, 1),
            "humidity_pct": base_hum,
            "wind_speed_kmh": 11.4,
            "rainfall_mm": forecast[0]["rain_mm"],
            "et0_mm": forecast[0]["et0_mm"],
        },
        "recent_rainfall_24h_mm": 0.0 if rain_pattern[0] < 2 else 2.5,
        "expected_rainfall_7d_mm": round(sum(d["rain_mm"] for d in forecast), 1),
        "forecast_7d": forecast,
        "source": "Seasonal Simulation Fallback (Open-Meteo unavailable)",
        "is_simulated": True,
        "warning": reason,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


async def fetch_weather(lat: float, lon: float) -> Dict[str, Any]:
    key = f"weather:{round(lat, 2)}:{round(lon, 2)}"
    cached = cache_get(key)
    if cached:
        return cached

    settings = get_settings()
    params = {
        "latitude": lat,
        "longitude": lon,
        "current": "temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m",
        "daily": (
            "temperature_2m_max,temperature_2m_min,precipitation_sum,"
            "precipitation_probability_max,wind_speed_10m_max,"
            "et0_fao_evapotranspiration,relative_humidity_2m_mean"
        ),
        "past_days": 2,
        "forecast_days": 7,
        "timezone": "Asia/Kolkata",
    }

    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(settings.open_meteo_url, params=params)
            resp.raise_for_status()
            raw = resp.json()

        daily = raw.get("daily", {})
        dates = daily.get("time", [])
        tmax = daily.get("temperature_2m_max", [])
        tmin = daily.get("temperature_2m_min", [])
        rain = daily.get("precipitation_sum", [])
        rprob = daily.get("precipitation_probability_max", [])
        wind = daily.get("wind_speed_10m_max", [])
        et0 = daily.get("et0_fao_evapotranspiration", [])
        rh_mean = daily.get("relative_humidity_2m_mean", [])

        today_str = datetime.now(timezone.utc).astimezone(
            timezone(timedelta(hours=5, minutes=30))
        ).date().isoformat()

        past_rain = 0.0
        forecast: List[Dict[str, Any]] = []
        for idx, d_str in enumerate(dates):
            r_val = float(rain[idx] or 0.0) if idx < len(rain) else 0.0
            if d_str < today_str:
                past_rain += r_val
                continue
            if len(forecast) >= 7:
                break
            forecast.append(
                {
                    "date": d_str,
                    "temp_max": round(float(tmax[idx] or 30.0), 1) if idx < len(tmax) else 30.0,
                    "temp_min": round(float(tmin[idx] or 20.0), 1) if idx < len(tmin) else 20.0,
                    "humidity_mean": int(round(float(rh_mean[idx] or 55))) if idx < len(rh_mean) and rh_mean[idx] is not None else 55,
                    "rain_mm": round(r_val, 1),
                    "rain_probability": int(round(float(rprob[idx] or 0))) if idx < len(rprob) and rprob[idx] is not None else 0,
                    "wind_max_kmh": round(float(wind[idx] or 10.0), 1) if idx < len(wind) else 10.0,
                    "et0_mm": round(float(et0[idx] or 4.2), 2) if idx < len(et0) and et0[idx] is not None else 4.2,
                }
            )

        current_raw = raw.get("current", {})
        result = {
            "latitude": round(float(raw.get("latitude", lat)), 4),
            "longitude": round(float(raw.get("longitude", lon)), 4),
            "current": {
                "temperature_c": round(float(current_raw.get("temperature_2m", forecast[0]["temp_max"] if forecast else 30.0)), 1),
                "humidity_pct": int(round(float(current_raw.get("relative_humidity_2m", 55)))),
                "wind_speed_kmh": round(float(current_raw.get("wind_speed_10m", 10.0)), 1),
                "rainfall_mm": round(float(current_raw.get("precipitation", 0.0)), 1),
                "et0_mm": forecast[0]["et0_mm"] if forecast else 4.2,
            },
            "recent_rainfall_24h_mm": round(past_rain, 1),
            "expected_rainfall_7d_mm": round(sum(d["rain_mm"] for d in forecast), 1),
            "forecast_7d": forecast,
            "source": "Open-Meteo Live Weather API (FAO ET0)",
            "is_simulated": False,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        cache_set(key, result)
        return result
    except Exception as exc:
        fallback = _build_fallback_weather(
            lat, lon, f"Open-Meteo request failed ({type(exc).__name__}). Showing seasonal simulation."
        )
        return fallback
