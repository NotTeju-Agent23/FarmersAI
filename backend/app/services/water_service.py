"""
Water availability analysis combining farmer-reported source status with
curated district-level Central Ground Water Board (CGWB) reference context.
Exact borewell water table depth is NEVER fabricated.
"""

from datetime import datetime, timezone
from typing import Any, Dict

# Qualitative CGWB district context summaries for demo Maharashtra districts
CGWB_DISTRICT_CONTEXT: Dict[str, Dict[str, str]] = {
    "nagpur": {
        "category": "Safe to Semi-Critical (taluka dependent)",
        "aquifer_type": "Deccan Basalt / Alluvial pockets",
        "advisory": "Adopt drip/sprinkler for cotton & soybean; avoid unnecessary midday flooding.",
    },
    "wardha": {
        "category": "Safe to Semi-Critical",
        "aquifer_type": "Deccan Basalt",
        "advisory": "Farm ponds and rainwater harvesting significantly improve post-monsoon reliability.",
    },
    "amravati": {
        "category": "Semi-Critical to Over-Exploited (some talukas)",
        "aquifer_type": "Purna Alluvial / Basalt",
        "advisory": "Micro-irrigation strongly advised; verify local salinity if using deep borewells.",
    },
    "yavatmal": {
        "category": "Safe to Semi-Critical",
        "aquifer_type": "Deccan Basalt",
        "advisory": "Protective irrigation at flowering/boll stages gives highest yield per liter.",
    },
    "akola": {
        "category": "Semi-Critical",
        "aquifer_type": "Purna Valley Alluvial / Basalt",
        "advisory": "Monitor borewell yield and salinity; schedule drip early morning.",
    },
    "nashik": {
        "category": "Semi-Critical (select blocks)",
        "aquifer_type": "Deccan Basalt",
        "advisory": "Use drip + mulching for horticulture and onion to conserve dry-season reserves.",
    },
    "pune": {
        "category": "Safe to Semi-Critical (drought-prone east)",
        "aquifer_type": "Deccan Basalt",
        "advisory": "Eastern talukas (e.g., Baramati) benefit greatly from canal + drip pairing.",
    },
    "solapur": {
        "category": "Semi-Critical to Critical",
        "aquifer_type": "Deccan Basalt",
        "advisory": "Prioritize water-efficient crops and drip fertigation during summer months.",
    },
    "jalgaon": {
        "category": "Semi-Critical to Over-Exploited (select blocks)",
        "aquifer_type": "Tapi Alluvial / Basalt",
        "advisory": "Micro-irrigation is essential to sustain groundwater levels long-term.",
    },
}

SOURCE_NOTES: Dict[str, str] = {
    "borewell": "Farmer-reported borewell supply. Exact static/pumping depth is not measured remotely.",
    "open_well": "Farmer-reported open well supply. Recharge varies significantly with monsoon rainfall.",
    "canal": "Canal rotation schedules depend on local irrigation department release timing.",
    "farm_pond": "Stored rainwater supply. Track remaining storage depth before dry-spell planning.",
    "rainfed": "No assured irrigation source reported; schedule highlights protective rain-harvesting actions.",
}


def analyze_water_availability(
    district: str,
    water_source: str,
    groundwater_status: str,
    water_notes: str = "",
) -> Dict[str, Any]:
    dist_key = (district or "").strip().lower()
    cgwb = CGWB_DISTRICT_CONTEXT.get(
        dist_key,
        {
            "category": "District CGWB summary not preloaded — verify locally",
            "aquifer_type": "Regional aquifer (check CGWB India-WRIS portal)",
            "advisory": "Provide local borewell/well level updates during calls for sharper schedules.",
        },
    )
    gw = (groundwater_status or "unknown").lower()
    constraints = {
        "abundant": "Adequate reported water supply for planned irrigation cycle.",
        "moderate": "Moderate supply; prioritize efficient irrigation timing (early morning / evening).",
        "low": "Limited supply; use drip/mulching and prioritize critical flowering/fruiting stages.",
        "critical": "Very scarce water reported; reserve water strictly for crop survival & critical stages.",
        "unknown": "Water availability not yet specified by farmer. Ask during consultation before final sizing.",
    }
    return {
        "water_source": water_source,
        "source_note": SOURCE_NOTES.get(water_source, SOURCE_NOTES["borewell"]),
        "farmer_reported_groundwater_status": gw,
        "operational_guidance": constraints.get(gw, constraints["unknown"]),
        "farmer_notes": water_notes,
        "cgwb_regional_context": cgwb,
        "exact_borewell_depth_available": False,
        "data_label": "Farmer-reported + qualitative CGWB regional reference",
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
