"""
WhatsApp Cloud API Integration (Meta Business Platform).
When WHATSAPP_PHONE_NUMBER_ID and WHATSAPP_ACCESS_TOKEN are configured, sends
a real WhatsApp message + document link. Otherwise operates in transparent
DEMO/SIMULATED mode and NEVER claims a real message was delivered.
"""

from datetime import datetime, timezone
import uuid
from typing import Any, Dict
import httpx
from app.config import get_settings


def _normalize_phone(phone: str) -> str:
    digits = "".join(ch for ch in (phone or "") if ch.isdigit())
    if len(digits) == 10:
        return "91" + digits
    return digits


async def send_whatsapp_report(
    to_phone: str,
    farmer_name: str,
    crop_name: str,
    recommendation: str,
    daily_liters: float,
    savings_pct: float,
    report_download_url: str,
    consent_given: bool,
) -> Dict[str, Any]:
    if not consent_given:
        return {
            "status": "blocked_no_consent",
            "delivered": False,
            "is_simulated": True,
            "message": "Explicit farmer consent is required before sending WhatsApp reports.",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    settings = get_settings()
    phone = _normalize_phone(to_phone)
    summary_body = (
        f"Namaskar {farmer_name}! Your KisanJal AI farm report for {crop_name.title()} is ready.\n"
        f"• Irrigation Advice: {recommendation}\n"
        f"• Est. Daily Water: {int(round(daily_liters)):,} L/day\n"
        f"• Est. Savings vs Flood: {savings_pct:.0f}%\n"
        f"• Download PDF: {report_download_url}\n"
        f"(Verify topsoil moisture physically before operating your pump.)"
    )

    if not settings.whatsapp_configured:
        return {
            "status": "simulated",
            "delivered": False,
            "is_simulated": True,
            "recipient": phone,
            "message_id": f"sim_wa_{uuid.uuid4().hex[:12]}",
            "preview_text": summary_body,
            "message": (
                "DEMO MODE: Meta WhatsApp Cloud API credentials are not configured. "
                "The message payload was prepared and logged — NO real WhatsApp message was sent."
            ),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    endpoint = (
        f"https://graph.facebook.com/{settings.whatsapp_api_version}/"
        f"{settings.whatsapp_phone_number_id}/messages"
    )
    payload = {
        "messaging_product": "whatsapp",
        "to": phone,
        "type": "text",
        "text": {"preview_url": True, "body": summary_body},
    }
    headers = {
        "Authorization": f"Bearer {settings.whatsapp_access_token}",
        "Content-Type": "application/json",
    }

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(endpoint, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
            msg_id = (data.get("messages") or [{}])[0].get("id")
            return {
                "status": "sent",
                "delivered": True,
                "is_simulated": False,
                "recipient": phone,
                "message_id": msg_id,
                "preview_text": summary_body,
                "message": "WhatsApp report summary sent via Meta Cloud API.",
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
    except Exception as exc:
        return {
            "status": "failed",
            "delivered": False,
            "is_simulated": False,
            "recipient": phone,
            "message": f"WhatsApp Cloud API call failed: {type(exc).__name__}",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
