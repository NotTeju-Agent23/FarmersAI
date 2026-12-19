from datetime import datetime, timezone
from typing import Dict, List, Any
import httpx
from app.config import get_settings
from app.services.cache import cache_get, cache_set

# Verified Maharashtra village & district coordinates (used for quick lookup & offline fallback)
MAHARASHTRA_LOCATIONS: List[Dict[str, Any]] = [
    {"name": "Kamptee", "district": "Nagpur", "state": "Maharashtra", "latitude": 21.2256, "longitude": 79.1997},
    {"name": "Nagpur", "district": "Nagpur", "state": "Maharashtra", "latitude": 21.1458, "longitude": 79.0882},
    {"name": "Wardha", "district": "Wardha", "state": "Maharashtra", "latitude": 20.7453, "longitude": 78.6022},
    {"name": "Amravati", "district": "Amravati", "state": "Maharashtra", "latitude": 20.9374, "longitude": 77.7796},
    {"name": "Yavatmal", "district": "Yavatmal", "state": "Maharashtra", "latitude": 20.3888, "longitude": 78.1204},
    {"name": "Akola", "district": "Akola", "state": "Maharashtra", "latitude": 20.7002, "longitude": 77.0082},
    {"name": "Nashik", "district": "Nashik", "state": "Maharashtra", "latitude": 19.9975, "longitude": 73.7898},
    {"name": "Niphad", "district": "Nashik", "state": "Maharashtra", "latitude": 20.0772, "longitude": 74.1045},
    {"name": "Pune", "district": "Pune", "state": "Maharashtra", "latitude": 18.5204, "longitude": 73.8567},
    {"name": "Baramati", "district": "Pune", "state": "Maharashtra", "latitude": 18.1517, "longitude": 74.5777},
    {"name": "Chhatrapati Sambhajinagar", "district": "Chhatrapati Sambhajinagar", "state": "Maharashtra", "latitude": 19.8762, "longitude": 75.3433},
    {"name": "Jalgaon", "district": "Jalgaon", "state": "Maharashtra", "latitude": 21.0077, "longitude": 75.5626},
    {"name": "Solapur", "district": "Solapur", "state": "Maharashtra", "latitude": 17.6599, "longitude": 75.9064},
    {"name": "Kolhapur", "district": "Kolhapur", "state": "Maharashtra", "latitude": 16.7050, "longitude": 74.2433},
    {"name": "Latur", "district": "Latur", "state": "Maharashtra", "latitude": 18.4088, "longitude": 76.5604},
    {"name": "Satara", "district": "Satara", "state": "Maharashtra", "latitude": 17.6805, "longitude": 74.0183},
    {"name": "Ahmednagar", "district": "Ahilyanagar", "state": "Maharashtra", "latitude": 19.0948, "longitude": 74.7480},
    {"name": "Chandrapur", "district": "Chandrapur", "state": "Maharashtra", "latitude": 19.9615, "longitude": 79.2961},
]


def match_preset_location(query: str) -> List[Dict[str, Any]]:
    q = (query or "").strip().lower()
    if not q:
        return MAHARASHTRA_LOCATIONS[:8]
    return [
        loc
        for loc in MAHARASHTRA_LOCATIONS
        if q in loc["name"].lower() or q in loc["district"].lower() or q in loc["state"].lower()
    ]


async def geocode_location(query: str) -> Dict[str, Any]:
    q = (query or "").strip()
    if not q:
        return {
            "results": MAHARASHTRA_LOCATIONS[:8],
            "source": "Curated Maharashtra Reference Coordinates",
            "is_simulated": False,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }

    cache_key = f"geocode:{q.lower()}"
    cached = cache_get(cache_key)
    if cached:
        return cached

    settings = get_settings()
    try:
        async with httpx.AsyncClient(timeout=6.0) as client:
            resp = await client.get(
                settings.open_meteo_geocode_url,
                params={"name": q, "count": 6, "language": "en", "format": "json"},
            )
            resp.raise_for_status()
            data = resp.json()
            raw_results = data.get("results") or []
            results = [
                {
                    "name": r.get("name", q),
                    "district": r.get("admin2") or r.get("name", ""),
                    "state": r.get("admin1") or "India",
                    "country": r.get("country", "India"),
                    "latitude": round(float(r["latitude"]), 4),
                    "longitude": round(float(r["longitude"]), 4),
                }
                for r in raw_results
            ]
            # Prioritize India results
            india = [r for r in results if r.get("country") == "India"]
            final = india or results
            if not final:
                final = match_preset_location(q)
                payload = {
                    "results": final,
                    "source": "Curated Maharashtra Reference Coordinates (fallback)",
                    "is_simulated": False,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                }
            else:
                payload = {
                    "results": final,
                    "source": "Open-Meteo Geocoding API",
                    "is_simulated": False,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                }
            cache_set(cache_key, payload, ttl_seconds=86400)
            return payload
    except Exception as exc:
        fallback = match_preset_location(q)
        return {
            "results": fallback,
            "source": "Curated Maharashtra Reference Coordinates (API offline)",
            "is_simulated": False,
            "warning": f"Live geocoding unavailable: {type(exc).__name__}",
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
