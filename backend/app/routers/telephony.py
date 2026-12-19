"""
Telephony webhooks for Twilio / Exotel + transparent Phone Call Simulator
for hackathon demonstrations when live telecom credentials are not configured.
"""

from datetime import datetime, timezone
from xml.sax.saxutils import escape
from fastapi import APIRouter, Depends, Form, HTTPException
from fastapi.responses import Response
from sqlalchemy.orm import Session
from app.auth import get_current_user
from app.config import get_settings
from app.database import get_db
from app.models import Conversation, Farm, Farmer, User
from app.schemas import SimulateCallRequest
from app.services.assistant_engine import GREETINGS, process_assistant_turn
from app.services.audit import log_event

router = APIRouter(prefix="/api/v1/telephony", tags=["telephony"])


@router.get("/status")
def telephony_status():
    s = get_settings()
    return {
        "provider": s.telephony_provider,
        "configured": s.telephony_configured,
        "mode": "live" if s.telephony_configured else "demo_simulator",
        "virtual_number": s.twilio_phone_number or s.exotel_virtual_number or "Not configured (use browser call simulator)",
        "webhooks": {
            "incoming": "/api/v1/telephony/incoming",
            "respond": "/api/v1/telephony/respond",
        },
        "note": (
            "Live telephony webhooks are active."
            if s.telephony_configured
            else "DEMO MODE: No Exotel/Twilio credentials configured. Real PSTN calls are not active; use the interactive Phone Call Simulator."
        ),
    }


@router.post("/incoming")
def twilio_incoming_call(
    From: str = Form(default=""),
    Language: str = Form(default="hi"),
):
    lang = Language if Language in ("en", "hi", "mr") else "hi"
    speech_lang = {"en": "en-IN", "hi": "hi-IN", "mr": "mr-IN"}[lang]
    greeting = escape(GREETINGS[lang])
    action_url = f"{get_settings().public_base_url}/api/v1/telephony/respond?lang={lang}"
    twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Gather input="speech" language="{speech_lang}" action="{escape(action_url)}" method="POST" timeout="6">
    <Say language="{speech_lang}">{greeting}</Say>
  </Gather>
  <Say language="{speech_lang}">We did not hear a response. Please call KisanJal AI again.</Say>
</Response>"""
    return Response(content=twiml, media_type="application/xml")


@router.post("/respond")
async def twilio_respond(
    SpeechResult: str = Form(default=""),
    lang: str = "hi",
):
    speech_lang = {"en": "en-IN", "hi": "hi-IN", "mr": "mr-IN"}.get(lang, "hi-IN")
    reply, _, _, done = await process_assistant_turn(SpeechResult or "soybean nagpur flowering", lang, {})
    safe_reply = escape(reply.replace("\n", " "))
    if done:
        twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Say language="{speech_lang}">{safe_reply}</Say>
  <Hangup/>
</Response>"""
    else:
        action_url = f"{get_settings().public_base_url}/api/v1/telephony/respond?lang={lang}"
        twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Gather input="speech" language="{speech_lang}" action="{escape(action_url)}" method="POST" timeout="6">
    <Say language="{speech_lang}">{safe_reply}</Say>
  </Gather>
</Response>"""
    return Response(content=twiml, media_type="application/xml")


@router.post("/simulate-call")
async def simulate_phone_call(
    payload: SimulateCallRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Transparently simulates the 12-step phone call workflow end-to-end using the
    real weather/ML intelligence engine. Never claims a real PSTN call occurred.
    """
    farmer = db.query(Farmer).filter(Farmer.user_id == user.id).first()
    if not farmer:
        raise HTTPException(status_code=404, detail="Farmer profile not found.")
    farm = (
        db.query(Farm).filter(Farm.farm_id == payload.farm_id, Farm.farmer_id == farmer.farmer_id).first()
        if payload.farm_id
        else (farmer.farms[0] if farmer.farms else None)
    )

    lang = payload.language
    turns = []
    now = datetime.now(timezone.utc).isoformat()
    turns.append({"role": "assistant", "text": GREETINGS[lang], "timestamp": now})

    from app.services.assistant_engine import _loc_label, _stage_label
    from app.services.crop_kb import get_crop_info

    crop_info = get_crop_info(payload.crop_name)
    crop_hi = crop_info["name_hi"]
    crop_mr = crop_info["name_mr"]
    loc_hi = _loc_label(payload.location_text, "hi")
    loc_mr = _loc_label(payload.location_text, "mr")
    stage_hi = _stage_label(payload.growth_stage, "hi")
    stage_mr = _stage_label(payload.growth_stage, "mr")

    farmer_lines = {
        "en": [
            f"I am growing {payload.crop_name}.",
            f"My farm is near {payload.location_text}, around {payload.area_acres} acres.",
            f"It is currently in the {payload.growth_stage} stage. Black cotton soil with drip borewell.",
        ],
        "hi": [
            f"मैं {crop_hi} की खेती कर रहा हूँ।",
            f"मेरा खेत {loc_hi} के पास {payload.area_acres} एकड़ है।",
            f"फसल अभी {stage_hi} अवस्था में है। काली मिट्टी और ड्रिप बोरवेल है।",
        ],
        "mr": [
            f"मी {crop_mr} पिकाची शेती करत आहे.",
            f"माझे शेत {loc_mr} जवळ {payload.area_acres} एकर आहे.",
            f"पीक सध्या {stage_mr} अवस्थेत आहे. काळी जमीन आणि ठिबक बोरवेल आहे.",
        ],
    }[lang]

    slots: dict = {}
    analysis_payload = None
    for line in farmer_lines:
        turns.append({"role": "user", "text": line, "timestamp": datetime.now(timezone.utc).isoformat()})
        reply, slots, analysis_payload, _ = await process_assistant_turn(line, lang, slots)
        turns.append({"role": "assistant", "text": reply, "timestamp": datetime.now(timezone.utc).isoformat()})

    wb = analysis_payload["analysis"]["water_balance"] if analysis_payload else None
    summary = (
        f"[SIMULATED CALL] Crop: {wb['crop_name']} ({wb['growth_stage']}), "
        f"Advice: {analysis_payload['analysis']['recommendation']}, "
        f"Est. Water: {int(round(wb['daily_gross_liters'])):,} L/day"
        if wb
        else "[SIMULATED CALL] Completed."
    )

    conv = Conversation(
        farmer_id=farmer.farmer_id,
        farm_id=farm.farm_id if farm else None,
        channel="phone_sim",
        language=lang,
        transcript_json=turns,
        extracted_slots_json=slots,
        summary=summary,
        consent_recorded=payload.whatsapp_consent,
        status="completed",
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)

    log_event(
        db,
        "phone_call_simulated",
        f"Simulated phone call completed for {farmer.name} ({payload.crop_name}, {payload.location_text})",
        actor_user_id=user.id,
        metadata={"conversation_id": conv.conversation_id, "is_simulated": True},
    )

    return {
        "is_simulated": True,
        "mode_label": "Simulated Phone Call Demo (no live PSTN call placed)",
        "conversation_id": conv.conversation_id,
        "transcript": turns,
        "extracted_slots": slots,
        "analysis_payload": analysis_payload,
        "summary": summary,
    }
