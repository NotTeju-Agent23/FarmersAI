from datetime import datetime, timezone
import httpx
from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session
from app.auth import get_current_admin
from app.config import get_settings
from app.database import get_db
from app.ml.predictor import get_model_info
from app.models import Conversation, Crop, Farm, Farmer, Report, SystemLog, User
from app.services.cache import cache_stats

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


@router.get("/overview")
def overview(_: User = Depends(get_current_admin), db: Session = Depends(get_db)):
    total_farmers = db.query(Farmer).count()
    total_farms = db.query(Farm).count()
    total_calls = db.query(Conversation).count()
    total_reports = db.query(Report).count()
    active_users = db.query(User).filter(User.is_active == True).count()  # noqa: E712
    total_savings_liters = db.query(func.coalesce(func.sum(Report.potential_savings_liters), 0.0)).scalar() or 0.0
    avg_savings_pct = db.query(func.coalesce(func.avg(Report.potential_savings_pct), 0.0)).scalar() or 0.0

    recent_convs = db.query(Conversation).order_by(Conversation.created_at.desc()).limit(8).all()
    recent_reports = db.query(Report).order_by(Report.generated_at.desc()).limit(8).all()

    # District breakdown
    district_rows = (
        db.query(Farm.district, func.count(Farm.farm_id))
        .group_by(Farm.district)
        .order_by(func.count(Farm.farm_id).desc())
        .limit(8)
        .all()
    )
    crop_rows = (
        db.query(Crop.crop_name, func.count(Crop.crop_id))
        .filter(Crop.is_active == True)  # noqa: E712
        .group_by(Crop.crop_name)
        .all()
    )

    return {
        "kpis": {
            "total_farmers": total_farmers,
            "total_farms": total_farms,
            "total_ai_calls": total_calls,
            "total_reports": total_reports,
            "active_users": active_users,
            "estimated_water_savings_liters": round(float(total_savings_liters), 0),
            "avg_savings_pct": round(float(avg_savings_pct), 1),
        },
        "district_distribution": [{"district": d or "Other", "farms": c} for d, c in district_rows],
        "crop_distribution": [{"crop": c.title(), "count": n} for c, n in crop_rows],
        "recent_conversations": [
            {
                "conversation_id": c.conversation_id,
                "farmer_name": c.farmer.name if c.farmer else "Farmer",
                "channel": c.channel,
                "language": c.language,
                "summary": c.summary,
                "status": c.status,
                "created_at": c.created_at.isoformat(),
            }
            for c in recent_convs
        ],
        "recent_recommendations": [
            {
                "report_id": r.report_id,
                "farmer_name": r.farmer.name if r.farmer else "Farmer",
                "farm_name": r.farm.name if r.farm else "Farm",
                "recommendation": r.irrigation_recommendation,
                "confidence": r.confidence,
                "water_liters": r.estimated_water_liters,
                "whatsapp_status": r.whatsapp_status,
                "generated_at": r.generated_at.isoformat(),
            }
            for r in recent_reports
        ],
        "weather_alerts": [
            {
                "region": "Vidarbha (Nagpur / Wardha / Yavatmal)",
                "severity": "info",
                "message": "Check Open-Meteo 7-day rain probability before scheduling flood irrigation on black cotton soil.",
            },
            {
                "region": "Western Maharashtra (Baramati / Solapur)",
                "severity": "advisory",
                "message": "Higher daytime ET0 increases drip efficiency benefits during flowering and boll/fruit stages.",
            },
        ],
    }


@router.get("/farmers")
def list_farmers(
    q: str = Query(default=""),
    _: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    rows = db.query(Farmer).order_by(Farmer.created_at.desc()).all()
    ql = q.strip().lower()
    result = []
    for f in rows:
        if ql and not (
            ql in f.name.lower()
            or ql in f.phone.lower()
            or ql in f.district.lower()
            or ql in f.village.lower()
        ):
            continue
        crops = []
        total_area = 0.0
        for fm in f.farms:
            total_area += fm.area_acres
            for cr in fm.crops:
                if cr.is_active:
                    crops.append(cr.crop_name)
        result.append(
            {
                "farmer_id": f.farmer_id,
                "name": f.name,
                "phone": f.phone,
                "preferred_language": f.preferred_language,
                "village": f.village,
                "district": f.district,
                "state": f.state,
                "farms_count": len(f.farms),
                "total_acres": round(total_area, 2),
                "active_crops": crops,
                "reports_count": len(f.reports),
                "conversations_count": len(f.conversations),
                "voice_consent": f.voice_consent,
                "whatsapp_consent": f.whatsapp_consent,
                "created_at": f.created_at.isoformat(),
            }
        )
    return result


@router.get("/logs")
def list_logs(
    limit: int = Query(default=50, ge=5, le=200),
    _: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    rows = db.query(SystemLog).order_by(SystemLog.created_at.desc()).limit(limit).all()
    return [
        {
            "log_id": l.log_id,
            "event_type": l.event_type,
            "severity": l.severity,
            "message": l.message,
            "metadata": l.metadata_json,
            "created_at": l.created_at.isoformat(),
        }
        for l in rows
    ]


@router.get("/system-status")
async def system_status(_: User = Depends(get_current_admin), db: Session = Depends(get_db)):
    s = get_settings()
    checks = []

    # Open-Meteo probe
    try:
        async with httpx.AsyncClient(timeout=4.0) as client:
            r = await client.get(s.open_meteo_url, params={"latitude": 21.15, "longitude": 79.09, "current": "temperature_2m"})
            ok = r.status_code == 200
            checks.append({"service": "Open-Meteo Weather API", "status": "live" if ok else "degraded", "detail": f"HTTP {r.status_code}"})
    except Exception as exc:
        checks.append({"service": "Open-Meteo Weather API", "status": "fallback", "detail": f"Unreachable ({type(exc).__name__}); seasonal fallback active."})

    # SoilGrids probe
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await client.get(s.soilgrids_url, params=[("lon", 79.09), ("lat", 21.15), ("property", "clay"), ("depth", "0-5cm"), ("value", "mean")])
            ok = r.status_code == 200
            checks.append({"service": "ISRIC SoilGrids v2.0", "status": "live" if ok else "degraded", "detail": f"HTTP {r.status_code} (regional estimates)"})
    except Exception as exc:
        checks.append({"service": "ISRIC SoilGrids v2.0", "status": "fallback", "detail": f"Unreachable ({type(exc).__name__}); ICAR regional reference active."})

    checks.append({
        "service": "Meta WhatsApp Cloud API",
        "status": "live" if s.whatsapp_configured else "demo_mode",
        "detail": "Credentials configured" if s.whatsapp_configured else "Not configured — transparent simulation mode active.",
    })
    checks.append({
        "service": "Telephony (Exotel / Twilio)",
        "status": "live" if s.telephony_configured else "demo_mode",
        "detail": f"Provider: {s.telephony_provider}" if s.telephony_configured else "Not configured — interactive browser simulator active.",
    })
    checks.append({
        "service": "LLM Conversational Polish",
        "status": "live" if s.llm_configured else "builtin_nlu",
        "detail": "External LLM key active" if s.llm_configured else "Built-in multilingual slot-filling NLU active (EN/HI/MR).",
    })
    checks.append({
        "service": "Database Engine",
        "status": "live",
        "detail": "SQLite (swap DATABASE_URL for PostgreSQL)" if s.database_url.startswith("sqlite") else "PostgreSQL connected",
    })

    ml = get_model_info()
    return {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "services": checks,
        "cache": cache_stats(),
        "ml_model": {
            "model_type": ml.get("model_type"),
            "held_out_accuracy": ml.get("held_out_accuracy"),
            "held_out_macro_f1": ml.get("held_out_macro_f1"),
            "dataset_type": ml.get("dataset_type"),
            "trained_at": ml.get("trained_at"),
        },
        "db_counts": {
            "farmers": db.query(Farmer).count(),
            "farms": db.query(Farm).count(),
            "reports": db.query(Report).count(),
        },
    }
