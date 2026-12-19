from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.auth import get_current_user
from app.database import get_db
from app.models import Conversation, Farm, Farmer, User
from app.schemas import AssistantMessageRequest, AssistantSessionCreate
from app.services.assistant_engine import GREETINGS, process_assistant_turn
from app.services.audit import log_event

router = APIRouter(prefix="/api/v1/assistant", tags=["assistant"])


def _get_farmer(user: User, db: Session) -> Farmer:
    farmer = db.query(Farmer).filter(Farmer.user_id == user.id).first()
    if not farmer:
        raise HTTPException(status_code=404, detail="Farmer profile required for assistant consultations.")
    return farmer


@router.post("/session")
def start_session(payload: AssistantSessionCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    farmer = _get_farmer(user, db)
    if payload.voice_consent:
        farmer.voice_consent = True

    initial_slots = {}
    farm = None
    if payload.farm_id:
        farm = db.query(Farm).filter(Farm.farm_id == payload.farm_id, Farm.farmer_id == farmer.farmer_id).first()
    elif farmer.farms:
        farm = farmer.farms[0]

    # Seed only basic location from farmer profile so assistant still feels natural
    if farmer.district:
        initial_slots["district"] = farmer.district
    if farm:
        initial_slots["latitude"] = farm.latitude
        initial_slots["longitude"] = farm.longitude
        initial_slots["area_acres"] = farm.area_acres
        initial_slots["soil_type"] = farm.soil_type
        initial_slots["irrigation_method"] = farm.irrigation_method
        initial_slots["water_source"] = farm.water_source
        initial_slots["groundwater_status"] = farm.groundwater_status
        initial_slots["location"] = farm.village or farm.district

    greeting = GREETINGS.get(payload.language, GREETINGS["hi"])
    transcript = [{
        "role": "assistant",
        "text": greeting,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }]

    conv = Conversation(
        farmer_id=farmer.farmer_id,
        farm_id=farm.farm_id if farm else None,
        channel=payload.channel,
        language=payload.language,
        transcript_json=transcript if payload.voice_consent else [],
        extracted_slots_json=initial_slots,
        consent_recorded=payload.voice_consent,
        status="active",
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)

    log_event(
        db,
        "assistant_session_started",
        f"Started {payload.channel} session ({payload.language.upper()}) for {farmer.name}",
        actor_user_id=user.id,
        metadata={"conversation_id": conv.conversation_id, "consent": payload.voice_consent},
    )
    return {
        "conversation_id": conv.conversation_id,
        "language": conv.language,
        "channel": conv.channel,
        "greeting": greeting,
        "extracted_slots": conv.extracted_slots_json,
        "consent_recorded": conv.consent_recorded,
    }


@router.post("/message")
async def send_message(payload: AssistantMessageRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conv = db.query(Conversation).filter(Conversation.conversation_id == payload.conversation_id).first()
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    if user.role != "admin" and conv.farmer.user_id != user.id:
        raise HTTPException(status_code=403, detail="Access denied.")

    lang = payload.language or conv.language
    conv.language = lang
    reply, updated_slots, analysis_payload, ready_for_report = await process_assistant_turn(
        user_message=payload.message,
        language=lang,
        existing_slots=conv.extracted_slots_json or {},
    )

    conv.extracted_slots_json = updated_slots
    if analysis_payload:
        wb = analysis_payload["analysis"]["water_balance"]
        conv.summary = (
            f"Crop: {wb['crop_name']} ({wb['growth_stage']}), "
            f"Advice: {analysis_payload['analysis']['recommendation']}, "
            f"Water: {int(round(wb['daily_gross_liters'])):,} L/day"
        )
        conv.status = "completed"

    if conv.consent_recorded:
        now = datetime.now(timezone.utc).isoformat()
        transcript = list(conv.transcript_json or [])
        transcript.append({"role": "user", "text": payload.message, "timestamp": now})
        transcript.append({"role": "assistant", "text": reply, "timestamp": now})
        conv.transcript_json = transcript

    db.commit()
    db.refresh(conv)

    return {
        "conversation_id": conv.conversation_id,
        "reply": reply,
        "language": lang,
        "extracted_slots": updated_slots,
        "analysis_payload": analysis_payload,
        "ready_for_report": ready_for_report,
        "transcript_stored": conv.consent_recorded,
    }


@router.get("/sessions")
def list_sessions(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role == "admin":
        rows = db.query(Conversation).order_by(Conversation.updated_at.desc()).limit(30).all()
    else:
        farmer = _get_farmer(user, db)
        rows = (
            db.query(Conversation)
            .filter(Conversation.farmer_id == farmer.farmer_id)
            .order_by(Conversation.updated_at.desc())
            .limit(20)
            .all()
        )
    return [
        {
            "conversation_id": c.conversation_id,
            "farmer_name": c.farmer.name if c.farmer else "Farmer",
            "channel": c.channel,
            "language": c.language,
            "summary": c.summary,
            "status": c.status,
            "consent_recorded": c.consent_recorded,
            "transcript": c.transcript_json if c.consent_recorded else [],
            "extracted_slots": c.extracted_slots_json,
            "created_at": c.created_at.isoformat(),
        }
        for c in rows
    ]
