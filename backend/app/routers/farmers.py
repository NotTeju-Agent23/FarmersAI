from datetime import date
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.auth import get_current_user
from app.database import get_db
from app.ml.predictor import predict_irrigation
from app.models import Conversation, Farm, Farmer, IrrigationSchedule, Report, User
from app.schemas import FarmerUpdate
from app.services.crop_kb import get_crop_info
from app.services.water_service import analyze_water_availability
from app.services.weather_service import fetch_weather

router = APIRouter(prefix="/api/v1/farmers", tags=["farmers"])


def _get_farmer(user: User, db: Session) -> Farmer:
    farmer = db.query(Farmer).filter(Farmer.user_id == user.id).first()
    if not farmer:
        raise HTTPException(status_code=404, detail="Farmer profile not found.")
    return farmer


@router.get("/me/dashboard")
async def get_dashboard(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    farmer = _get_farmer(user, db)
    farms = db.query(Farm).filter(Farm.farmer_id == farmer.farmer_id).order_by(Farm.farm_id.asc()).all()
    primary_farm = farms[0] if farms else None

    weather = None
    analysis = None
    water = None
    schedule = []
    active_crop = None

    if primary_farm:
        active_crop = next((c for c in primary_farm.crops if c.is_active), None)
        crop_name = active_crop.crop_name if active_crop else "soybean"
        growth_stage = active_crop.growth_stage if active_crop else "vegetative"
        weather = await fetch_weather(primary_farm.latitude, primary_farm.longitude)
        rain_today = weather["forecast_7d"][0]["rain_mm"] if weather["forecast_7d"] else 0.0
        days_since = (
            max(0, (date.today() - primary_farm.last_irrigated_date).days)
            if primary_farm.last_irrigated_date
            else 4
        )
        analysis = predict_irrigation(
            crop_name=crop_name,
            growth_stage=growth_stage,
            area_acres=primary_farm.area_acres,
            soil_type=primary_farm.soil_type,
            irrigation_method=primary_farm.irrigation_method,
            temp_c=weather["current"]["temperature_c"],
            humidity_pct=weather["current"]["humidity_pct"],
            recent_rain_24h_mm=weather["recent_rainfall_24h_mm"],
            expected_rain_24h_mm=rain_today,
            et0_mm=weather["current"]["et0_mm"],
            days_since_last_irrigation=days_since,
            measured_soil_moisture=primary_farm.measured_soil_moisture,
            groundwater_status=primary_farm.groundwater_status,
        )
        water = analyze_water_availability(
            primary_farm.district,
            primary_farm.water_source,
            primary_farm.groundwater_status,
            primary_farm.water_notes,
        )
        sched_rows = (
            db.query(IrrigationSchedule)
            .filter(IrrigationSchedule.farm_id == primary_farm.farm_id)
            .order_by(IrrigationSchedule.date.asc())
            .limit(7)
            .all()
        )
        schedule = [
            {
                "schedule_id": s.schedule_id,
                "date": s.date.isoformat(),
                "recommended_mm": s.recommended_mm,
                "recommended_liters": s.recommended_liters,
                "rain_expected_mm": s.rain_expected_mm,
                "action": s.action,
                "reason": s.reason,
                "status": s.status,
            }
            for s in sched_rows
        ]

    latest_report = (
        db.query(Report)
        .filter(Report.farmer_id == farmer.farmer_id)
        .order_by(Report.generated_at.desc())
        .first()
    )
    conv_count = db.query(Conversation).filter(Conversation.farmer_id == farmer.farmer_id).count()
    report_count = db.query(Report).filter(Report.farmer_id == farmer.farmer_id).count()

    return {
        "farmer": {
            "farmer_id": farmer.farmer_id,
            "name": farmer.name,
            "phone": farmer.phone,
            "preferred_language": farmer.preferred_language,
            "village": farmer.village,
            "district": farmer.district,
            "state": farmer.state,
            "voice_consent": farmer.voice_consent,
            "whatsapp_consent": farmer.whatsapp_consent,
        },
        "primary_farm": (
            {
                "farm_id": primary_farm.farm_id,
                "name": primary_farm.name,
                "village": primary_farm.village,
                "district": primary_farm.district,
                "state": primary_farm.state,
                "latitude": primary_farm.latitude,
                "longitude": primary_farm.longitude,
                "area_acres": primary_farm.area_acres,
                "soil_type": primary_farm.soil_type,
                "irrigation_method": primary_farm.irrigation_method,
                "water_source": primary_farm.water_source,
                "groundwater_status": primary_farm.groundwater_status,
                "measured_soil_moisture": primary_farm.measured_soil_moisture,
                "last_irrigated_date": primary_farm.last_irrigated_date.isoformat() if primary_farm.last_irrigated_date else None,
            }
            if primary_farm
            else None
        ),
        "active_crop": (
            {
                "crop_id": active_crop.crop_id,
                "crop_name": active_crop.crop_name,
                "variety": active_crop.variety,
                "growth_stage": active_crop.growth_stage,
                "sowing_date": active_crop.sowing_date.isoformat() if active_crop.sowing_date else None,
                "kb": get_crop_info(active_crop.crop_name),
            }
            if active_crop
            else None
        ),
        "farms_count": len(farms),
        "conversations_count": conv_count,
        "reports_count": report_count,
        "weather": weather,
        "analysis": analysis,
        "water": water,
        "schedule": schedule,
        "latest_report": (
            {
                "report_id": latest_report.report_id,
                "irrigation_recommendation": latest_report.irrigation_recommendation,
                "estimated_water_liters": latest_report.estimated_water_liters,
                "potential_savings_pct": latest_report.potential_savings_pct,
                "whatsapp_status": latest_report.whatsapp_status,
                "generated_at": latest_report.generated_at.isoformat(),
                "report_url": latest_report.report_url,
            }
            if latest_report
            else None
        ),
    }


@router.put("/me")
def update_farmer(payload: FarmerUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    farmer = _get_farmer(user, db)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(farmer, field, value)
    db.commit()
    db.refresh(farmer)
    return {
        "farmer_id": farmer.farmer_id,
        "name": farmer.name,
        "phone": farmer.phone,
        "preferred_language": farmer.preferred_language,
        "village": farmer.village,
        "district": farmer.district,
        "state": farmer.state,
        "voice_consent": farmer.voice_consent,
        "whatsapp_consent": farmer.whatsapp_consent,
    }
