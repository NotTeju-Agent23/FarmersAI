from datetime import date
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.auth import get_current_user
from app.database import get_db
from app.ml.predictor import get_model_info, predict_irrigation
from app.ml.scheduler import generate_smart_schedule
from app.models import Farm, IrrigationSchedule, User
from app.schemas import IrrigationAnalyzeRequest, ScheduleGenerateRequest, ScheduleStatusUpdate
from app.services.audit import log_event
from app.services.weather_service import fetch_weather

router = APIRouter(prefix="/api/v1/irrigation", tags=["irrigation"])


@router.get("/model-info")
def model_info():
    return get_model_info()


@router.post("/analyze")
async def analyze(payload: IrrigationAnalyzeRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    farm = None
    if payload.farm_id:
        farm = db.query(Farm).filter(Farm.farm_id == payload.farm_id).first()
        if not farm:
            raise HTTPException(status_code=404, detail="Farm not found.")
        if user.role != "admin" and farm.farmer.user_id != user.id:
            raise HTTPException(status_code=403, detail="Access denied.")

    active_crop = next((c for c in farm.crops if c.is_active), None) if farm else None
    lat = payload.latitude if payload.latitude is not None else (farm.latitude if farm else 21.1458)
    lon = payload.longitude if payload.longitude is not None else (farm.longitude if farm else 79.0882)
    crop_name = payload.crop_name or (active_crop.crop_name if active_crop else "soybean")
    growth_stage = payload.growth_stage or (active_crop.growth_stage if active_crop else "vegetative")
    area_acres = payload.area_acres or (farm.area_acres if farm else 2.5)
    soil_type = payload.soil_type or (farm.soil_type if farm else "black_cotton")
    irrigation_method = payload.irrigation_method or (farm.irrigation_method if farm else "drip")
    groundwater_status = payload.groundwater_status or (farm.groundwater_status if farm else "moderate")
    measured = (
        payload.measured_soil_moisture
        if payload.measured_soil_moisture is not None
        else (farm.measured_soil_moisture if farm else None)
    )
    days_since = (
        payload.days_since_last_irrigation
        if payload.days_since_last_irrigation is not None
        else (max(0, (date.today() - farm.last_irrigated_date).days) if (farm and farm.last_irrigated_date) else 4)
    )

    weather = await fetch_weather(lat, lon)
    rain_today = weather["forecast_7d"][0]["rain_mm"] if weather["forecast_7d"] else 0.0

    result = predict_irrigation(
        crop_name=crop_name,
        growth_stage=growth_stage,
        area_acres=area_acres,
        soil_type=soil_type,
        irrigation_method=irrigation_method,
        temp_c=weather["current"]["temperature_c"],
        humidity_pct=weather["current"]["humidity_pct"],
        recent_rain_24h_mm=weather["recent_rainfall_24h_mm"],
        expected_rain_24h_mm=rain_today,
        et0_mm=weather["current"]["et0_mm"],
        days_since_last_irrigation=days_since,
        measured_soil_moisture=measured,
        groundwater_status=groundwater_status,
    )
    result["weather"] = {
        "source": weather["source"],
        "is_simulated": weather["is_simulated"],
        "temperature_c": weather["current"]["temperature_c"],
        "humidity_pct": weather["current"]["humidity_pct"],
        "et0_mm": weather["current"]["et0_mm"],
        "recent_rain_24h_mm": weather["recent_rainfall_24h_mm"],
        "expected_rain_today_mm": rain_today,
        "expected_rain_7d_mm": weather["expected_rainfall_7d_mm"],
        "updated_at": weather["updated_at"],
    }
    log_event(
        db,
        "irrigation_analyzed",
        f"Analyzed {crop_name} ({growth_stage}): {result['recommendation']} ({int(result['confidence']*100)}%)",
        actor_user_id=user.id,
        metadata={"farm_id": payload.farm_id, "daily_liters": result["water_balance"]["daily_gross_liters"]},
    )
    return result


@router.post("/schedule/generate")
async def create_schedule(payload: ScheduleGenerateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    farm = db.query(Farm).filter(Farm.farm_id == payload.farm_id).first()
    if not farm:
        raise HTTPException(status_code=404, detail="Farm not found.")
    if user.role != "admin" and farm.farmer.user_id != user.id:
        raise HTTPException(status_code=403, detail="Access denied.")

    active_crop = next((c for c in farm.crops if c.is_active), None)
    crop_name = active_crop.crop_name if active_crop else "soybean"
    growth_stage = active_crop.growth_stage if active_crop else "vegetative"
    weather = await fetch_weather(farm.latitude, farm.longitude)

    gen = generate_smart_schedule(
        crop_name=crop_name,
        growth_stage=growth_stage,
        area_acres=farm.area_acres,
        soil_type=farm.soil_type,
        irrigation_method=farm.irrigation_method,
        forecast_7d=weather["forecast_7d"],
        recent_rain_24h_mm=weather["recent_rainfall_24h_mm"],
        groundwater_status=farm.groundwater_status,
        days=payload.days,
    )

    # Replace upcoming schedules for this farm
    db.query(IrrigationSchedule).filter(IrrigationSchedule.farm_id == farm.farm_id).delete()
    saved = []
    for item in gen["schedule"]:
        row = IrrigationSchedule(
            farm_id=farm.farm_id,
            date=date.fromisoformat(item["date"]),
            recommended_mm=item["recommended_mm"],
            recommended_liters=item["recommended_liters"],
            rain_expected_mm=item["rain_expected_mm"],
            action=item["action"],
            reason=item["reason"],
            status="planned",
        )
        db.add(row)
        db.flush()
        saved.append({**item, "schedule_id": row.schedule_id})
    db.commit()

    log_event(
        db,
        "schedule_generated",
        f"Generated {len(saved)}-day irrigation schedule for '{farm.name}' ({crop_name})",
        actor_user_id=user.id,
    )
    return {**gen, "schedule": saved, "weather_source": weather["source"], "is_simulated": weather["is_simulated"]}


@router.get("/schedule/{farm_id}")
def get_schedule(farm_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    farm = db.query(Farm).filter(Farm.farm_id == farm_id).first()
    if not farm:
        raise HTTPException(status_code=404, detail="Farm not found.")
    if user.role != "admin" and farm.farmer.user_id != user.id:
        raise HTTPException(status_code=403, detail="Access denied.")
    rows = (
        db.query(IrrigationSchedule)
        .filter(IrrigationSchedule.farm_id == farm_id)
        .order_by(IrrigationSchedule.date.asc())
        .all()
    )
    return {
        "farm_id": farm_id,
        "schedule": [
            {
                "schedule_id": r.schedule_id,
                "date": r.date.isoformat(),
                "recommended_mm": r.recommended_mm,
                "recommended_liters": r.recommended_liters,
                "rain_expected_mm": r.rain_expected_mm,
                "action": r.action,
                "reason": r.reason,
                "status": r.status,
            }
            for r in rows
        ],
    }


@router.patch("/schedule/{schedule_id}")
def update_schedule_status(
    schedule_id: int,
    payload: ScheduleStatusUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = db.query(IrrigationSchedule).filter(IrrigationSchedule.schedule_id == schedule_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Schedule entry not found.")
    if user.role != "admin" and row.farm.farmer.user_id != user.id:
        raise HTTPException(status_code=403, detail="Access denied.")
    row.status = payload.status
    db.commit()
    return {"schedule_id": row.schedule_id, "status": row.status}
