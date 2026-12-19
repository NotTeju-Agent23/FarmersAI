"""
KisanJal Assistant — Multilingual (EN / HI / MR) Conversational Engine.
Combines rich Devanagari + Romanized (Hinglish / Minglish) slot-filling NLU
with real Agricultural Intelligence (Open-Meteo weather + FAO-56 water balance
+ Random Forest classifier). Optional Gemini/OpenAI phrasing enhances replies
when API keys are set, strictly grounded in backend-computed metrics.
"""

import re
from typing import Any, Dict, Optional, Tuple
import httpx
from app.config import get_settings
from app.ml.predictor import predict_irrigation
from app.services.crop_kb import get_crop_info
from app.services.geo_service import MAHARASHTRA_LOCATIONS
from app.services.weather_service import fetch_weather

GREETINGS = {
    "en": "Namaskar! Welcome to KisanJal AI. I can help you plan irrigation and protect your crop. Which crop are you growing right now?",
    "hi": "नमस्कार! KisanJal AI में आपका स्वागत है। मैं आपकी सिंचाई और फसल की सलाह में मदद कर सकता हूँ। आप अभी कौन सी फसल की खेती कर रहे हैं?",
    "mr": "नमस्कार! KisanJal AI मध्ये आपले स्वागत आहे. मी तुम्हाला सिंचन आणि पीक सल्ल्यासाठी मदत करू शकतो. तुम्ही सध्या कोणते पीक घेत आहात?",
}

QUESTIONS = {
    "crop_name": {
        "en": "Which crop are you growing (for example soybean, cotton, wheat, rice, maize, sugarcane, pulses, or vegetables)?",
        "hi": "आप किस फसल की खेती कर रहे हैं (जैसे सोयाबीन, कपास, गेहूं, धान, मक्का, गन्ना, दलहन या सब्जियां)?",
        "mr": "तुम्ही कोणते पीक घेत आहात (उदा. सोयाबीन, कापूस, गहू, भात, मका, ऊस, कडधान्य किंवा भाजीपाला)?",
    },
    "location": {
        "en": "Which village or district is your farm located in?",
        "hi": "आपका खेत किस गांव या जिले में है?",
        "mr": "तुमचे शेत कोणत्या गावात किंवा जिल्ह्यात आहे?",
    },
    "growth_stage": {
        "en": "What growth stage is your crop in right now — initial, vegetative, flowering, fruiting/pod-filling, or maturity?",
        "hi": "आपकी फसल अभी किस अवस्था में है — शुरुआती, बढ़वार, फूल आने, फल या फली बनने, या पकने की अवस्था में?",
        "mr": "तुमचे पीक सध्या कोणत्या अवस्थेत आहे — सुरुवातीची, वाढीची, फुलोरा, शेंगा किंवा फळधारणा, की पक्वतेची?",
    },
}

STAGE_LABELS = {
    "initial": {"en": "initial", "hi": "शुरुआती", "mr": "सुरुवातीची"},
    "vegetative": {"en": "vegetative", "hi": "बढ़वार", "mr": "वाढीची"},
    "flowering": {"en": "flowering", "hi": "फूल आने की", "mr": "फुलोरा"},
    "fruiting": {"en": "fruiting/pod-filling", "hi": "फल/फली बनने की", "mr": "शेंगा/फळधारणा"},
    "maturity": {"en": "maturity", "hi": "पकने की", "mr": "पक्वतेची"},
}

METHOD_LABELS = {
    "drip": {"en": "drip", "hi": "ड्रिप (टपक)", "mr": "ठिबक"},
    "sprinkler": {"en": "sprinkler", "hi": "फव्वारा (स्प्रिंकलर)", "mr": "तुषार"},
    "furrow": {"en": "furrow", "hi": "सरी/नाली", "mr": "सरी-वरंबा"},
    "flood": {"en": "flood", "hi": "खुली/बाढ़", "mr": "पाटपाणी"},
}

SOIL_LABELS = {
    "black_cotton": {"en": "black cotton", "hi": "काली कपास", "mr": "काळी कापूस"},
    "loamy": {"en": "loamy", "hi": "दोमट", "mr": "पोयटा"},
    "clay": {"en": "clay", "hi": "चिकनी", "mr": "चिकण"},
    "sandy_loam": {"en": "sandy loam", "hi": "बलुई दोमट", "mr": "वाळूसर पोयटा"},
    "red": {"en": "red", "hi": "लाल", "mr": "तांबडी"},
    "alluvial": {"en": "alluvial", "hi": "जलोढ़", "mr": "गाळाची"},
}

CITY_LABELS = {
    "Kamptee": {"en": "Kamptee", "hi": "कामठी", "mr": "कामठी"},
    "Nagpur": {"en": "Nagpur", "hi": "नागपुर", "mr": "नागपूर"},
    "Wardha": {"en": "Wardha", "hi": "वर्धा", "mr": "वर्धा"},
    "Amravati": {"en": "Amravati", "hi": "अमरावती", "mr": "अमरावती"},
    "Yavatmal": {"en": "Yavatmal", "hi": "यवतमाल", "mr": "यवतमाळ"},
    "Akola": {"en": "Akola", "hi": "अकोला", "mr": "अकोला"},
    "Nashik": {"en": "Nashik", "hi": "नासिक", "mr": "नाशिक"},
    "Niphad": {"en": "Niphad", "hi": "निफाड़", "mr": "निफाड"},
    "Pune": {"en": "Pune", "hi": "पुणे", "mr": "पुणे"},
    "Baramati": {"en": "Baramati", "hi": "बारामती", "mr": "बारामती"},
    "Chhatrapati Sambhajinagar": {"en": "Chhatrapati Sambhajinagar", "hi": "छत्रपति संभाजीनगर", "mr": "छत्रपती संभाजीनगर"},
    "Jalgaon": {"en": "Jalgaon", "hi": "जलगांव", "mr": "जळगाव"},
    "Solapur": {"en": "Solapur", "hi": "सोलापुर", "mr": "सोलापूर"},
    "Kolhapur": {"en": "Kolhapur", "hi": "कोल्हापुर", "mr": "कोल्हापूर"},
    "Latur": {"en": "Latur", "hi": "लातूर", "mr": "लातूर"},
    "Satara": {"en": "Satara", "hi": "सतारा", "mr": "सातारा"},
    "Ahmednagar": {"en": "Ahilyanagar", "hi": "अहिल्यानगर", "mr": "अहिल्यानगर"},
    "Chandrapur": {"en": "Chandrapur", "hi": "चंद्रपुर", "mr": "चंद्रपूर"},
}

CROP_PATTERNS = {
    "soybean": ["soybean", "soya", "soyabean", "soybin", "सोयाबीन", "सोया", "सोयाबिन"],
    "cotton": ["cotton", "kapas", "kapus", "kaapus", "कपास", "कापूस", "कापुस", "कपस"],
    "wheat": ["wheat", "gehu", "gahu", "gehun", "गेहूं", "गेहू", "गहू", "गहु"],
    "rice": ["rice", "paddy", "dhan", "bhat", "chawal", "धान", "चावल", "भात"],
    "maize": ["maize", "corn", "makka", "maka", "मक्का", "मका", "मकाई"],
    "sugarcane": ["sugarcane", "ganna", "oos", "us", "गन्ना", "ऊस", "उस"],
    "pulses": ["pulses", "tur", "toor", "arhar", "chana", "harbhara", "chickpea", "moong", "dal", "दलहन", "तूर", "तुअर", "अरहर", "चना", "हरभरा", "मूग", "मूंग", "कडधान्य"],
    "vegetables": ["vegetable", "tomato", "onion", "kanda", "pyaj", "tamatar", "brinjal", "chilli", "bhaji", "sabji", "सब्जी", "सब्जियां", "टमाटर", "प्याज", "भाजीपाला", "भाजी", "कांदा", "टोमॅटो", "मिरची", "वांगी"],
}

STAGE_PATTERNS = {
    "initial": ["initial", "sowing", "germinat", "seedling", "perni", "buwai", "shuru", "शुरुआती", "शुरू", "बुवाई", "अंकुर", "सुरुवाती", "सुरुवातीची", "पेरणी", "लागवड"],
    "vegetative": ["vegetative", "growing", "leaf", "branch", "growth", "badhwar", "wadh", "vadh", "बढ़वार", "बढवार", "विकास", "पत्ते", "वाढ", "वाढीची", "वाढत"],
    "flowering": ["flowering", "flower", "bloom", "phool", "fulora", "phulora", "phule", "fule", "फूल", "फुल", "फुलोरा", "फुले", "फुलं"],
    "fruiting": ["fruiting", "pod", "boll", "grain", "milk", "fruit", "filling", "fali", "phali", "shenga", "bond", "dana", "फली", "फल", "दाना", "शेंगा", "शेंग", "बोंड", "फळधारणा", "फळ"],
    "maturity": ["maturity", "harvest", "ripen", "pakne", "kapni", "katai", "पकने", "पकी", "कटाई", "पक्व", "पक्वतेची", "कापणी"],
}

SOIL_PATTERNS = {
    "black_cotton": ["black", "vertisol", "regur", "kali", "kaali", "काली", "काळी", "रेगूर", "रेगुर"],
    "sandy_loam": ["sandy", "retili", "balui", "walusar", "बलुई", "रेतीली", "वाळूसर", "वाळू"],
    "clay": ["clay", "chikni", "chikan", "चिकनी", "चिकण"],
    "alluvial": ["alluvial", "jalodh", "galachi", "जलोढ़", "गाळाची"],
    "red": ["red", "lal", "tambdi", "लाल", "तांबडी"],
    "loamy": ["loam", "domat", "poyta", "दोमट", "पोयटा"],
}

WATER_SOURCE_PATTERNS = {
    "borewell": ["borewell", "bore", "tubewell", "borwel", "बोरवेल", "बोर", "नलकूप"],
    "open_well": ["open well", "well", "kua", "vihir", "कुआं", "कुआँ", "कुआ", "विहीर", "विहिर"],
    "canal": ["canal", "nahar", "kalwa", "kalva", "नहर", "कालवा"],
    "farm_pond": ["pond", "shet tale", "shetatale", "talab", "तालाब", "शेततळे", "तळे"],
    "rainfed": ["rainfed", "rain only", "barish", "pausavar", "कोरडवाहू", "बारिश पर", "पावसावर"],
}

IRRIGATION_METHOD_PATTERNS = {
    "drip": ["drip", "thibak", "tapak", "टपक", "ड्रिप", "ठिबक"],
    "sprinkler": ["sprinkler", "tushar", "fawara", "फव्वारा", "स्प्रिंकलर", "तुषार"],
    "furrow": ["furrow", "ridge", "sari", "nali", "सरी", "नाली", "वरंबा"],
    "flood": ["flood", "surface", "patpani", "pat", "खुला", "बाढ़", "पाट", "पाटपाणी"],
}

DEVANAGARI_CITY_ALIASES = {
    "नागपुर": "Nagpur", "नागपूर": "Nagpur",
    "वर्धा": "Wardha", "वर्धे": "Wardha",
    "अमरावती": "Amravati", "यवतमाल": "Yavatmal", "यवतमाळ": "Yavatmal",
    "अकोला": "Akola", "नाशिक": "Nashik", "नासिक": "Nashik",
    "पुणे": "Pune", "पुण्या": "Pune", "बारामती": "Baramati",
    "निफाड़": "Niphad", "निफाड": "Niphad",
    "जलगांव": "Jalgaon", "जळगाव": "Jalgaon",
    "सोलापुर": "Solapur", "सोलापूर": "Solapur",
    "कोल्हापुर": "Kolhapur", "कोल्हापूर": "Kolhapur",
    "लातूर": "Latur", "लातुर": "Latur",
    "सतारा": "Satara", "सातारा": "Satara",
    "अहमदनगर": "Ahmednagar", "अहिल्यानगर": "Ahmednagar",
    "संभाजीनगर": "Chhatrapati Sambhajinagar", "औरंगाबाद": "Chhatrapati Sambhajinagar",
    "कामठी": "Kamptee", "चंद्रपुर": "Chandrapur", "चंद्रपूर": "Chandrapur",
}


def _loc_label(name: str, lang: str) -> str:
    return CITY_LABELS.get(name, {}).get(lang, name)


def _stage_label(stage: str, lang: str) -> str:
    return STAGE_LABELS.get(stage, {}).get(lang, stage)


def _method_label(method: str, lang: str) -> str:
    return METHOD_LABELS.get(method, {}).get(lang, method)


def _soil_label(soil: str, lang: str) -> str:
    return SOIL_LABELS.get(soil, {}).get(lang, soil)


def _detect_intent(text: str) -> Optional[str]:
    low = text.lower()
    if any(w in low for w in ["thank", "dhanyavad", "dhanyawad", "shukriya", "धन्यवाद", "शुक्रिया", "आभार"]):
        return "thanks"
    if any(w in low for w in ["report", "pdf", "whatsapp", "रिपोर्ट", "पीडीएफ", "व्हाट्सएप", "अहवाल", "वॉट्सअॅप"]):
        return "report"
    if any(w in low for w in ["rain", "weather", "forecast", "barish", "mausam", "paus", "havaman", "बारिश", "मौसम", "पाऊस", "पाउस", "हवामान"]):
        return "weather"
    if any(w in low for w in ["soil", "mitti", "jamin", "ph", "मिट्टी", "जमीन", "माती"]) and any(
        q in low for q in ["?", "info", "tell", "about", "what", "check", "बताओ", "बताएं", "जानकारी", "कैसी", "माहिती", "कशी", "सांगा"]
    ):
        return "soil"
    if any(w in low for w in ["buy", "seller", "price", "market", "order", "purchase", "where", "खरीद", "विक्रेता", "कीमत", "किंमत", "बाजार", "मिलेगा", "कहाँ", "मिळेल", "कुठे", "हवा", "ऑर्डर"]):
        return "equipment"
    if any(w in low for w in ["how much", "kitna", "kiti", "liter", "पानी कितना", "कितना पानी", "किती पाणी", "पाणी किती"]):
        return "water_amount"
    if any(w in low for w in ["should i", "when", "today", "kab", "kadhi", "aaj", "सिंचाई", "सिंचन", "पानी", "पाणी", "irrigat", "water"]):
        return "irrigation"
    if any(w in low for w in ["hello", "hi", "namaskar", "namaste", "नमस्कार", "नमस्ते", "हॅलो", "हेलो"]):
        return "greeting"
    return None


def extract_slots(text: str, existing: Dict[str, Any]) -> Dict[str, Any]:
    slots = dict(existing or {})
    low = text.lower()

    for key, terms in CROP_PATTERNS.items():
        if any(t in low for t in terms):
            slots["crop_name"] = key
            break

    for key, terms in STAGE_PATTERNS.items():
        if any(t in low for t in terms):
            slots["growth_stage"] = key
            break

    for key, terms in SOIL_PATTERNS.items():
        if any(t in low for t in terms):
            slots["soil_type"] = key
            break

    for key, terms in WATER_SOURCE_PATTERNS.items():
        if any(t in low for t in terms):
            slots["water_source"] = key
            break

    for key, terms in IRRIGATION_METHOD_PATTERNS.items():
        if any(t in low for t in terms):
            slots["irrigation_method"] = key
            break

    if any(w in low for w in ["low water", "less water", "scarce", "drying", "kam pani", "kami pani", "कम पानी", "कमी पाणी", "अल्प"]):
        slots["groundwater_status"] = "low"
    elif any(w in low for w in ["plenty", "good water", "abundant", "enough", "bharpoore", "bharpur", "अच्छा पानी", "भरपूर", "पुरेसे"]):
        slots["groundwater_status"] = "abundant"
    elif any(w in low for w in ["medium", "moderate", "normal", "madhyam", "मध्यम", "ठीक"]):
        slots["groundwater_status"] = "moderate"

    area_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:acre|acres|ac|ekar|ekad|एकड़|एकर|एकड)", low)
    if area_match:
        val = float(area_match.group(1))
        if 0.1 <= val <= 500:
            slots["area_acres"] = val
    else:
        ha_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:hectare|hectares|ha|hektar|हेक्टेयर|हेक्टर)", low)
        if ha_match:
            val = float(ha_match.group(1)) * 2.471
            if 0.1 <= val <= 500:
                slots["area_acres"] = round(val, 2)

    for loc in MAHARASHTRA_LOCATIONS:
        if loc["name"].lower() in low or loc["district"].lower() in low:
            slots["location"] = loc["name"]
            slots["district"] = loc["district"]
            slots["latitude"] = loc["latitude"]
            slots["longitude"] = loc["longitude"]
            break

    for term, canonical in DEVANAGARI_CITY_ALIASES.items():
        if term in text:
            for loc in MAHARASHTRA_LOCATIONS:
                if loc["name"] == canonical:
                    slots["location"] = loc["name"]
                    slots["district"] = loc["district"]
                    slots["latitude"] = loc["latitude"]
                    slots["longitude"] = loc["longitude"]
                    break

    return slots


def _format_recommendation_reply(lang: str, slots: Dict[str, Any], weather: Dict[str, Any], analysis: Dict[str, Any]) -> str:
    wb = analysis["water_balance"]
    crop = get_crop_info(slots.get("crop_name", "soybean"))
    rec = analysis["recommendation"]
    liters = int(round(wb["daily_gross_liters"]))
    mm = wb["gross_irrigation_mm_day"]
    rain_7d = weather["expected_rainfall_7d_mm"]
    rain_today = weather["forecast_7d"][0]["rain_mm"] if weather["forecast_7d"] else 0.0
    temp = weather["current"]["temperature_c"]
    et0 = weather["current"]["et0_mm"]
    save_pct = wb["potential_savings_pct_vs_flood"]
    loc_raw = slots.get("location") or slots.get("district") or ""
    loc_name = _loc_label(loc_raw, lang) if loc_raw else {"en": "your area", "hi": "आपके क्षेत्र", "mr": "तुमच्या भागातील"}[lang]
    stage_lbl = _stage_label(wb["growth_stage"], lang)
    method_lbl = _method_label(wb["irrigation_method"], lang)
    is_sim = bool(weather.get("is_simulated"))

    if lang == "hi":
        rec_hi = {"Yes": "हाँ, सिंचाई करें", "No": "अभी सिंचाई रोकें", "Reassess": "खेत की नमी जांचकर निर्णय लें"}[rec]
        crop_label = crop["name_hi"]
        sim_hi = " (डेमो/वैकल्पिक मौसम)" if is_sim else " (लाइव ओपन-मेटिओ मौसम)"
        guard_hi = " महत्वपूर्ण अवस्था होने के कारण फसल सुरक्षा नियम लागू किया गया है।" if analysis.get("crop_safety_guardrail_applied") else ""
        return (
            f"धन्यवाद! मैंने {loc_name} के मौसम{sim_hi} और आपकी {crop_label} फसल ({stage_lbl} अवस्था, {wb['area_acres']} एकड़) का विश्लेषण पूरा कर लिया है।\n\n"
            f"• सलाह: {rec_hi} (विश्वास स्तर: {int(analysis['confidence']*100)}%){guard_hi}\n"
            f"• आज का तापमान: {temp}°C | वाष्पीकरण (ET0): {et0} मिमी/दिन | आज बारिश: {rain_today} मिमी | 7-दिन संभावित बारिश: {rain_7d} मिमी\n"
            f"• अनुमानित पानी की आवश्यकता: {mm:.1f} मिमी ({liters:,} लीटर/दिन, {method_lbl} विधि)\n"
            f"• पारंपरिक खुली सिंचाई की तुलना में संभावित बचत: {save_pct:.0f}%\n"
            f"नोट: पंप चलाने से पहले खेत की ऊपरी मिट्टी की नमी खुद जांचें। क्या आप यह पूरी रिपोर्ट पीडीएफ के रूप में अपने व्हाट्सएप पर पाना चाहेंगे?"
        )

    if lang == "mr":
        rec_mr = {"Yes": "होय, सिंचन करा", "No": "सध्या सिंचन थांबवा", "Reassess": "जमिनीतील ओलावा तपासून निर्णय घ्या"}[rec]
        crop_label = crop["name_mr"]
        sim_mr = " (डेमो/पर्यायी हवामान)" if is_sim else " (थेट ओपन-मेटिओ हवामान)"
        guard_mr = " पीक महत्त्वाच्या अवस्थेत असल्यामुळे पीक सुरक्षा नियम लागू केला आहे." if analysis.get("crop_safety_guardrail_applied") else ""
        return (
            f"धन्यवाद! मी {loc_name} चे हवामान{sim_mr} आणि तुमच्या {crop_label} पिकाचे ({stage_lbl} अवस्था, {wb['area_acres']} एकर) विश्लेषण पूर्ण केले आहे.\n\n"
            f"• सल्ला: {rec_mr} (खात्री: {int(analysis['confidence']*100)}%){guard_mr}\n"
            f"• आजचे तापमान: {temp}°C | बाष्पीभवन (ET0): {et0} मिमी/दिवस | आज पाऊस: {rain_today} मिमी | पुढील 7 दिवसांत संभाव्य पाऊस: {rain_7d} मिमी\n"
            f"• अंदाजित पाण्याची गरज: {mm:.1f} मिमी ({liters:,} लिटर/दिवस, {method_lbl} पद्धत)\n"
            f"• पारंपारिक पाटपाण्याच्या तुलनेत संभाव्य बचत: {save_pct:.0f}%\n"
            f"टीप: पंप सुरू करण्यापूर्वी जमिनीतील ओलावा प्रत्यक्ष तपासा. तुम्हाला हा संपूर्ण अहवाल पीडीएफ स्वरूपात व्हाट्सअॅपवर हवा आहे का?"
        )

    sim_en = " (Demo/fallback weather)" if is_sim else " (Live Open-Meteo)"
    guard_en = " Critical crop stage protection applied." if analysis.get("crop_safety_guardrail_applied") else ""
    return (
        f"Thank you! I analyzed {loc_name}'s weather{sim_en} and your {crop['name']} ({stage_lbl} stage, {wb['area_acres']} acres).\n\n"
        f"• Irrigation Advice: {rec} (Model confidence: {int(analysis['confidence']*100)}%){guard_en}\n"
        f"• Current Temp: {temp}°C | ET0: {et0} mm/day | Today's Rain: {rain_today} mm | 7-day Forecast Rain: {rain_7d} mm\n"
        f"• Estimated Water Requirement: {mm:.1f} mm/day ({liters:,} L/day using {method_lbl})\n"
        f"• Estimated Water Savings vs Flood: {save_pct:.0f}%\n"
        f"Note: Always verify topsoil moisture physically before pump operation. Would you like me to generate your PDF farm report for WhatsApp?"
    )


async def _optional_llm_polish(lang: str, user_msg: str, draft_reply: str) -> str:
    settings = get_settings()
    if not settings.llm_configured:
        return draft_reply
    lang_name = {"en": "English", "hi": "Hindi (Devanagari)", "mr": "Marathi (Devanagari)"}[lang]
    system_prompt = (
        f"You are KisanJal Assistant, a friendly, concise Indian agricultural voice assistant. "
        f"Reply strictly in {lang_name}. Keep EVERY number, unit, and recommendation from the draft response exact. "
        f"Never invent soil moisture sensor readings or groundwater depths. Keep it natural for speech (3-6 short sentences)."
    )
    if settings.gemini_api_key:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{settings.gemini_model}:generateContent"
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.post(
                    url,
                    params={"key": settings.gemini_api_key},
                    json={
                        "contents": [{"parts": [{"text": f"{system_prompt}\nFarmer said: {user_msg}\nGrounded draft:\n{draft_reply}"}]}],
                    },
                )
                resp.raise_for_status()
                text = resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
                if text:
                    return text
        except Exception:
            pass
    elif settings.openai_api_key:
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                    json={
                        "model": settings.openai_model,
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": f"Farmer said: {user_msg}\nGrounded draft:\n{draft_reply}"},
                        ],
                        "temperature": 0.3,
                        "max_tokens": 300,
                    },
                )
                resp.raise_for_status()
                text = resp.json()["choices"][0]["message"]["content"].strip()
                if text:
                    return text
        except Exception:
            pass
    return draft_reply


async def process_assistant_turn(
    user_message: str,
    language: str,
    existing_slots: Dict[str, Any],
) -> Tuple[str, Dict[str, Any], Optional[Dict[str, Any]], bool]:
    """
    Returns (assistant_reply, updated_slots, analysis_payload_or_none, ready_for_report).
    """
    lang = language if language in ("en", "hi", "mr") else "hi"
    prev_slots = dict(existing_slots or {})
    slots = extract_slots(user_message, prev_slots)
    intent = _detect_intent(user_message)

    # Friendly standalone intents
    if intent == "thanks":
        replies = {
            "en": "You are very welcome! Wishing you a healthy harvest. You can download your PDF report or send it on WhatsApp anytime.",
            "hi": "आपका बहुत-बहुत धन्यवाद! आपकी अच्छी फसल के लिए शुभकामनाएं। आप कभी भी अपनी पीडीएफ रिपोर्ट डाउनलोड कर सकते हैं या व्हाट्सएप पर भेज सकते हैं।",
            "mr": "खूप खूप धन्यवाद! तुमच्या चांगल्या पिकासाठी शुभेच्छा. तुम्ही कधीही तुमचा पीडीएफ अहवाल डाउनलोड करू शकता किंवा व्हाट्सअॅपवर पाठवू शकता.",
        }
        return replies[lang], slots, None, bool(slots.get("crop_name"))

    if intent == "report" and slots.get("crop_name"):
        replies = {
            "en": "Sure! Click 'Generate PDF Report' below to create your complete farm analysis PDF and preview it in WhatsApp.",
            "hi": "जी बिल्कुल! नीचे 'PDF रिपोर्ट बनाएं' पर क्लिक करें और व्हाट्सएप प्रीव्यू में अपनी पूरी खेत रिपोर्ट देखें।",
            "mr": "हो नक्कीच! खालील 'PDF अहवाल तयार करा' बटणावर क्लिक करा आणि व्हाट्सअॅप प्रीव्ह्यूमध्ये तुमचा संपूर्ण अहवाल पहा.",
        }
        return replies[lang], slots, None, True

    if intent == "equipment":
        replies = {
            "en": "You can browse verified demo irrigation sellers for drip kits, sprinklers, HDPE pipes, and moisture meters in the 'Irrigation Market' menu and request direct village delivery.",
            "hi": "आप 'सिंचाई बाज़ार' (Irrigation Market) में जाकर ड्रिप किट, स्प्रिंकलर, पाइप और नमी मीटर के स्थानीय विक्रेताओं से सीधे जुड़कर गांव में डिलीवरी मंगा सकते हैं।",
            "mr": "तुम्ही 'सिंचन बाजार' (Irrigation Market) मध्ये जाऊन ठिबक किट, तुषार, पाईप आणि ओलावा मीटरच्या स्थानिक विक्रेत्यांशी थेट संपर्क साधून गावात डिलिव्हरी मागवू शकता.",
        }
        return replies[lang], slots, None, False

    has_crop = bool(slots.get("crop_name"))
    has_loc = bool(slots.get("location") or slots.get("latitude"))
    has_stage = bool(slots.get("growth_stage"))
    got_new_slot = any(slots.get(k) != prev_slots.get(k) for k in ("crop_name", "location", "growth_stage", "area_acres", "soil_type", "irrigation_method"))

    if not has_crop and intent not in ("weather", "soil"):
        if intent == "greeting":
            return GREETINGS[lang], slots, None, False
        ack = {"en": "Got it. ", "hi": "ठीक है। ", "mr": "ठीक आहे. "}[lang]
        return (ack if prev_slots and not got_new_slot else "") + QUESTIONS["crop_name"][lang], slots, None, False

    if not has_loc and intent not in ("weather", "soil"):
        crop = get_crop_info(slots["crop_name"])
        if lang == "hi":
            reply = f"बहुत अच्छा, {crop['name_hi']}! {QUESTIONS['location']['hi']}"
        elif lang == "mr":
            reply = f"छान, {crop['name_mr']}! {QUESTIONS['location']['mr']}"
        else:
            reply = f"Great choice, {crop['name']}! {QUESTIONS['location']['en']}"
        return reply, slots, None, False

    # Direct weather-only question even before stage
    if intent == "weather" and (has_loc or True):
        lat = float(slots.get("latitude", 21.1458))
        lon = float(slots.get("longitude", 79.0882))
        weather = await fetch_weather(lat, lon)
        loc_raw = slots.get("location") or slots.get("district") or "Nagpur"
        loc_name = _loc_label(loc_raw, lang)
        temp = weather["current"]["temperature_c"]
        hum = weather["current"]["humidity_pct"]
        rain_today = weather["forecast_7d"][0]["rain_mm"] if weather["forecast_7d"] else 0.0
        rain_7d = weather["expected_rainfall_7d_mm"]
        et0 = weather["current"]["et0_mm"]
        if lang == "hi":
            src = "डेमो मौसम" if weather["is_simulated"] else "लाइव मौसम"
            reply = f"{loc_name} का {src}: तापमान {temp}°C, नमी {hum}%, आज संभावित बारिश {rain_today} मिमी, अगले 7 दिनों में कुल {rain_7d} मिमी बारिश और ET0 {et0} मिमी/दिन है।"
        elif lang == "mr":
            src = "डेमो हवामान" if weather["is_simulated"] else "थेट हवामान"
            reply = f"{loc_name} चे {src}: तापमान {temp}°C, आर्द्रता {hum}%, आज संभाव्य पाऊस {rain_today} मिमी, पुढील 7 दिवसांत एकूण {rain_7d} मिमी पाऊस आणि ET0 {et0} मिमी/दिवस आहे."
        else:
            src = "demo weather" if weather["is_simulated"] else "live weather"
            reply = f"{loc_name} {src}: {temp}°C, {hum}% humidity, {rain_today} mm rain today, {rain_7d} mm expected over 7 days, ET0 {et0} mm/day."
        if not has_crop:
            reply += "\n" + QUESTIONS["crop_name"][lang]
        return reply, slots, None, has_crop

    if intent == "soil" and not (slots.get("growth_stage") != prev_slots.get("growth_stage")):
        soil_lbl = _soil_label(slots.get("soil_type", "black_cotton"), lang)
        replies = {
            "en": f"Your farm profile lists {soil_lbl} soil. Remember: online SoilGrids data gives regional estimates, not live field moisture. Please check topsoil moisture physically or log a meter reading in Farm Profile.",
            "hi": f"आपकी प्रोफ़ाइल के अनुसार खेत में {soil_lbl} मिट्टी है। ध्यान दें: ऑनलाइन मिट्टी डेटा केवल क्षेत्रीय अनुमान होता है, खेत की सटीक नमी नहीं। पंप चलाने से पहले ऊपरी मिट्टी की नमी खुद जांचें।",
            "mr": f"तुमच्या प्रोफाइलनुसार शेतात {soil_lbl} जमीन आहे. लक्षात ठेवा: ऑनलाइन माती डेटा हा फक्त प्रादेशिक अंदाज असतो, प्रत्यक्ष ओलावा नाही. पंप सुरू करण्यापूर्वी जमिनीतील ओलावा प्रत्यक्ष तपासा.",
        }
        return replies[lang], slots, None, has_crop

    asks_advice = intent in ("irrigation", "water_amount", "report")
    if has_crop and not has_stage and not asks_advice:
        crop = get_crop_info(slots["crop_name"])
        loc_raw = slots.get("location") or slots.get("district") or ""
        loc_name = _loc_label(loc_raw, lang)
        if lang == "hi":
            return f"बढ़िया! {loc_name} में {crop['name_hi']} फसल नोट कर ली गई है। {QUESTIONS['growth_stage']['hi']}", slots, None, False
        if lang == "mr":
            return f"छान! {loc_name} मधील {crop['name_mr']} पीक नोंदवले आहे. {QUESTIONS['growth_stage']['mr']}", slots, None, False
        return f"Got it! {crop['name']} in {loc_name}. {QUESTIONS['growth_stage']['en']}", slots, None, False

    # Run full real weather + FAO-56 + Random Forest analysis!
    lat = float(slots.get("latitude", 21.1458))
    lon = float(slots.get("longitude", 79.0882))
    weather = await fetch_weather(lat, lon)
    rain_today = weather["forecast_7d"][0]["rain_mm"] if weather["forecast_7d"] else 0.0

    analysis = predict_irrigation(
        crop_name=slots.get("crop_name", "soybean"),
        growth_stage=slots.get("growth_stage", "vegetative"),
        area_acres=float(slots.get("area_acres", 2.0)),
        soil_type=slots.get("soil_type", "black_cotton"),
        irrigation_method=slots.get("irrigation_method", "drip"),
        temp_c=weather["current"]["temperature_c"],
        humidity_pct=weather["current"]["humidity_pct"],
        recent_rain_24h_mm=weather["recent_rainfall_24h_mm"],
        expected_rain_24h_mm=rain_today,
        et0_mm=weather["current"]["et0_mm"],
        days_since_last_irrigation=int(slots.get("days_since_last_irrigation", 4)),
        measured_soil_moisture=slots.get("measured_soil_moisture"),
        groundwater_status=slots.get("groundwater_status", "moderate"),
    )

    draft = _format_recommendation_reply(lang, slots, weather, analysis)
    final_reply = await _optional_llm_polish(lang, user_message, draft)

    payload = {
        "weather_summary": {
            "temperature_c": weather["current"]["temperature_c"],
            "humidity_pct": weather["current"]["humidity_pct"],
            "et0_mm": weather["current"]["et0_mm"],
            "rain_today_mm": rain_today,
            "rain_7d_mm": weather["expected_rainfall_7d_mm"],
            "source": weather["source"],
            "is_simulated": weather["is_simulated"],
        },
        "analysis": analysis,
    }
    return final_reply, slots, payload, True
