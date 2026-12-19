from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from app.auth import get_current_user
from app.database import get_db
from app.models import Farm, User, WeatherRecord
from app.services.crop_kb import IRRIGATION_EFFICIENCY, SOIL_TYPES, list_all_crops
from app.services.geo_service import MAHARASHTRA_LOCATIONS, geocode_location
from app.services.soil_service import fetch_soil
from app.services.water_service import analyze_water_availability
from app.services.weather_service import fetch_weather

router = APIRouter(prefix="/api/v1/intelligence", tags=["intelligence"])


@router.get("/locations/presets")
def location_presets():
    return {"locations": MAHARASHTRA_LOCATIONS}


@router.get("/geocode")
async def geocode(q: str = Query(default="", max_length=120)):
    return await geocode_location(q)


@router.get("/crops")
def crops_kb():
    return {
        "crops": list_all_crops(),
        "soil_types": SOIL_TYPES,
        "irrigation_methods": IRRIGATION_EFFICIENCY,
        "source": "Curated ICAR & FAO-56 Reference Database",
    }


@router.get("/weather")
async def weather(
    lat: Optional[float] = Query(default=None, ge=-90, le=90),
    lon: Optional[float] = Query(default=None, ge=-180, le=180),
    farm_id: Optional[int] = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    farm = None
    if farm_id:
        farm = db.query(Farm).filter(Farm.farm_id == farm_id).first()
        if not farm:
            raise HTTPException(status_code=404, detail="Farm not found.")
        if user.role != "admin" and farm.farmer.user_id != user.id:
            raise HTTPException(status_code=403, detail="Access denied.")
        lat = farm.latitude
        lon = farm.longitude
    if lat is None or lon is None:
        lat, lon = 21.1458, 79.0882

    data = await fetch_weather(lat, lon)
    if farm:
        rec = WeatherRecord(
            farm_id=farm.farm_id,
            temperature=data["current"]["temperature_c"],
            humidity=data["current"]["humidity_pct"],
            rainfall=data["current"]["rainfall_mm"],
            rainfall_expected_7d=data["expected_rainfall_7d_mm"],
            wind_speed=data["current"]["wind_speed_kmh"],
            et0=data["current"]["et0_mm"],
            forecast_json=data["forecast_7d"],
            source=data["source"],
            is_simulated=data["is_simulated"],
        )
        db.add(rec)
        db.commit()
    return data


@router.get("/soil")
async def soil(
    lat: Optional[float] = Query(default=None, ge=-90, le=90),
    lon: Optional[float] = Query(default=None, ge=-180, le=180),
    soil_type: Optional[str] = Query(default=None),
    farm_id: Optional[int] = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if farm_id:
        farm = db.query(Farm).filter(Farm.farm_id == farm_id).first()
        if not farm:
            raise HTTPException(status_code=404, detail="Farm not found.")
        if user.role != "admin" and farm.farmer.user_id != user.id:
            raise HTTPException(status_code=403, detail="Access denied.")
        lat = farm.latitude
        lon = farm.longitude
        soil_type = farm.soil_type
    if lat is None or lon is None:
        lat, lon = 21.1458, 79.0882
    return await fetch_soil(lat, lon, soil_type)


@router.get("/water")
def water(
    farm_id: int = Query(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    farm = db.query(Farm).filter(Farm.farm_id == farm_id).first()
    if not farm:
        raise HTTPException(status_code=404, detail="Farm not found.")
    if user.role != "admin" and farm.farmer.user_id != user.id:
        raise HTTPException(status_code=403, detail="Access denied.")
    return analyze_water_availability(
        farm.district,
        farm.water_source,
        farm.groundwater_status,
        farm.water_notes,
    )
