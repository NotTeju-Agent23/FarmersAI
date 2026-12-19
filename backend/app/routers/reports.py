from datetime import date, datetime, timezone
from pathlib import Path
import uuid
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from app.auth import get_current_user
from app.config import REPORTS_DIR, get_settings
from app.database import get_db
from app.ml.predictor import predict_irrigation
from app.ml.scheduler import generate_smart_schedule
from app.models import Farm, Report, User
from app.schemas import ReportGenerateRequest, ReportSendWhatsAppRequest
from app.services.audit import log_event
from app.services.pdf_service import generate_farm_report_pdf
from app.services.soil_service import fetch_soil
from app.services.water_service import analyze_water_availability
from app.services.weather_service import fetch_weather
from app.services.whatsapp_service import send_whatsapp_report

router = APIRouter(prefix="/api/v1/reports", tags=["reports"])


def _serialize_report(r: Report) -> dict:
    return {
        "report_id": r.report_id,
        "farmer_id": r.farmer_id,
        "farmer_name": r.farmer.name if r.farmer else "",
        "farm_id": r.farm_id,
        "farm_name": r.farm.name if r.farm else "",
        "language": r.language,
        "file_name": r.file_name,
        "report_url": r.report_url,
        "irrigation_recommendation": r.irrigation_recommendation,
        "confidence": r.confidence,
        "estimated_water_liters": r.estimated_water_liters,
        "weekly_water_liters": r.weekly_water_liters,
        "potential_savings_pct": r.potential_savings_pct,
        "potential_savings_liters": r.potential_savings_liters,
        "whatsapp_status": r.whatsapp_status,
        "whatsapp_consent": r.whatsapp_consent,
        "whatsapp_message_id": r.whatsapp_message_id,
        "summary_text": r.summary_text,
        "data_sources": r.data_sources_json,
        "generated_at": r.generated_at.isoformat(),
    }


@router.get("")
def list_reports(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role == "admin":
        rows = db.query(Report).order_by(Report.generated_at.desc()).limit(50).all()
    else:
        rows = (
            db.query(Report)
            .join(Farm, Report.farm_id == Farm.farm_id)
            .filter(Report.farmer_id == user.farmer.farmer_id)
            .order_by(Report.generated_at.desc())
            .all()
        )
    return [_serialize_report(r) for r in rows]


@router.post("/generate")
async def generate_report(
    payload: ReportGenerateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    farm = db.query(Farm).filter(Farm.farm_id == payload.farm_id).first()
    if not farm:
        raise HTTPException(status_code=404, detail="Farm not found.")
    if user.role != "admin" and farm.farmer.user_id != user.id:
        raise HTTPException(status_code=403, detail="Access denied.")

    farmer = farm.farmer
    active_crop = next((c for c in farm.crops if c.is_active), None)
    crop_dict = {
        "crop_name": active_crop.crop_name if active_crop else "soybean",
        "growth_stage": active_crop.growth_stage if active_crop else "vegetative",
    }

    weather = await fetch_weather(farm.latitude, farm.longitude)
    soil = await fetch_soil(farm.latitude, farm.longitude, farm.soil_type)
    water = analyze_water_availability(farm.district, farm.water_source, farm.groundwater_status, farm.water_notes)
    rain_today = weather["forecast_7d"][0]["rain_mm"] if weather["forecast_7d"] else 0.0
    days_since = (
        max(0, (date.today() - farm.last_irrigated_date).days)
        if farm.last_irrigated_date
        else 4
    )
    analysis = predict_irrigation(
        crop_name=crop_dict["crop_name"],
        growth_stage=crop_dict["growth_stage"],
        area_acres=farm.area_acres,
        soil_type=farm.soil_type,
        irrigation_method=farm.irrigation_method,
        temp_c=weather["current"]["temperature_c"],
        humidity_pct=weather["current"]["humidity_pct"],
        recent_rain_24h_mm=weather["recent_rainfall_24h_mm"],
        expected_rain_24h_mm=rain_today,
        et0_mm=weather["current"]["et0_mm"],
        days_since_last_irrigation=days_since,
        measured_soil_moisture=farm.measured_soil_moisture,
        groundwater_status=farm.groundwater_status,
    )
    schedule = generate_smart_schedule(
        crop_name=crop_dict["crop_name"],
        growth_stage=crop_dict["growth_stage"],
        area_acres=farm.area_acres,
        soil_type=farm.soil_type,
        irrigation_method=farm.irrigation_method,
        forecast_7d=weather["forecast_7d"],
        recent_rain_24h_mm=weather["recent_rainfall_24h_mm"],
        groundwater_status=farm.groundwater_status,
        days=7,
    )

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    file_name = f"kisanjal_report_{farm.farm_id}_{stamp}_{uuid.uuid4().hex[:6]}.pdf"
    pdf_path = REPORTS_DIR / file_name

    generate_farm_report_pdf(
        output_path=pdf_path,
        farmer={"name": farmer.name, "phone": farmer.phone},
        farm={
            "village": farm.village,
            "district": farm.district,
            "state": farm.state,
            "latitude": farm.latitude,
            "longitude": farm.longitude,
            "area_acres": farm.area_acres,
            "soil_type": farm.soil_type,
            "irrigation_method": farm.irrigation_method,
            "water_source": farm.water_source,
            "groundwater_status": farm.groundwater_status,
        },
        crop=crop_dict,
        weather=weather,
        soil=soil,
        water=water,
        analysis=analysis,
        schedule=schedule,
        language=payload.language,
    )

    wb = analysis["water_balance"]
    summary_text = (
        f"{crop_dict['crop_name'].title()} ({crop_dict['growth_stage']}) | "
        f"Advice: {analysis['recommendation']} ({int(analysis['confidence']*100)}%) | "
        f"Est. Daily: {int(round(wb['daily_gross_liters'])):,} L | "
        f"Est. Weekly Savings vs Flood: {int(round(schedule['weekly_savings_liters'])):,} L ({wb['potential_savings_pct_vs_flood']:.0f}%)"
    )

    report = Report(
        farmer_id=farmer.farmer_id,
        farm_id=farm.farm_id,
        language=payload.language,
        file_name=file_name,
        report_url=f"/api/v1/reports/__ID__/download",
        irrigation_recommendation=analysis["recommendation"],
        confidence=analysis["confidence"],
        estimated_water_liters=wb["daily_gross_liters"],
        weekly_water_liters=schedule["weekly_total_liters"],
        potential_savings_pct=wb["potential_savings_pct_vs_flood"],
        potential_savings_liters=schedule["weekly_savings_liters"],
        whatsapp_status="not_sent",
        whatsapp_consent=payload.whatsapp_consent,
        summary_text=summary_text,
        analysis_snapshot_json={"analysis": analysis, "schedule": schedule},
        data_sources_json={
            "weather": {"source": weather["source"], "is_simulated": weather["is_simulated"], "updated_at": weather["updated_at"]},
            "soil": {"source": soil["source"], "is_regional_estimate": True, "is_simulated": soil["is_simulated"], "updated_at": soil["updated_at"]},
            "water": {"source": water["data_label"], "updated_at": water["updated_at"]},
            "ml_model": {"source": analysis["model_source"]},
        },
    )
    db.add(report)
    db.flush()
    report.report_url = f"/api/v1/reports/{report.report_id}/download"
    db.commit()
    db.refresh(report)

    log_event(
        db,
        "report_generated",
        f"Generated PDF report #{report.report_id} for {farmer.name} ({farm.name}, {payload.language.upper()})",
        actor_user_id=user.id,
    )
    return _serialize_report(report)


@router.get("/{report_id}/download")
def download_report(report_id: int, db: Session = Depends(get_db)):
    report = db.query(Report).filter(Report.report_id == report_id).first()
    if not report:
        raise HTTPException(status_code=404, detail="Report not found.")
    path = Path(REPORTS_DIR) / report.file_name
    if not path.exists():
        raise HTTPException(status_code=404, detail="PDF file missing on disk.")
    return FileResponse(path=str(path), media_type="application/pdf", filename=report.file_name)


@router.post("/{report_id}/send-whatsapp")
async def send_report_whatsapp(
    report_id: int,
    payload: ReportSendWhatsAppRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    report = db.query(Report).filter(Report.report_id == report_id).first()
    if not report:
        raise HTTPException(status_code=404, detail="Report not found.")
    if user.role != "admin" and report.farmer.user_id != user.id:
        raise HTTPException(status_code=403, detail="Access denied.")

    settings = get_settings()
    active_crop = next((c for c in report.farm.crops if c.is_active), None)
    crop_name = active_crop.crop_name if active_crop else "soybean"
    download_url = f"{settings.public_base_url}{report.report_url}"
    target_phone = payload.phone_override or report.farmer.phone

    result = await send_whatsapp_report(
        to_phone=target_phone,
        farmer_name=report.farmer.name,
        crop_name=crop_name,
        recommendation=report.irrigation_recommendation,
        daily_liters=report.estimated_water_liters,
        savings_pct=report.potential_savings_pct,
        report_download_url=download_url,
        consent_given=payload.whatsapp_consent,
    )

    if payload.whatsapp_consent:
        report.whatsapp_consent = True
        report.farmer.whatsapp_consent = True
    if result["status"] in ("sent", "simulated", "failed"):
        report.whatsapp_status = result["status"]
        report.whatsapp_message_id = result.get("message_id")
    db.commit()

    log_event(
        db,
        "whatsapp_dispatch",
        f"WhatsApp report #{report.report_id} status: {result['status']} (simulated={result.get('is_simulated', True)})",
        actor_user_id=user.id,
        metadata={"report_id": report.report_id, "status": result["status"]},
    )
    return {"report": _serialize_report(report), "dispatch": result}
