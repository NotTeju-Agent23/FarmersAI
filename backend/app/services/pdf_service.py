"""
Professional Farm Analysis PDF Generator using ReportLab.
Includes farmer profile, crop & soil estimates, 7-day weather & irrigation schedule
with a visual bar chart, water savings, data sources, timestamps, and disclaimers.

Supports English cleanly out of the box, and attempts to load a Devanagari-capable
TrueType font (Nirmala/Mangal/Noto Sans Devanagari) on Windows/Linux for HI/MR text.
"""

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List
from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

FOREST_GREEN = colors.HexColor("#14532D")
LEAF_GREEN = colors.HexColor("#22C55E")
LIGHT_GREEN = colors.HexColor("#ECFDF5")
SOFT_BLUE = colors.HexColor("#0284C7")
LIGHT_BLUE = colors.HexColor("#F0F9FF")
CHARCOAL = colors.HexColor("#1F2937")
MUTED = colors.HexColor("#6B7280")
BORDER = colors.HexColor("#D1D5DB")


def _pick_font_for_lang(lang: str) -> str:
    if lang in ("hi", "mr"):
        candidates = [
            Path("C:/Windows/Fonts/Nirmala.ttf"),
            Path("C:/Windows/Fonts/mangal.ttf"),
            Path("/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf"),
        ]
        for p in candidates:
            if p.exists():
                font_name = f"Deva_{p.stem}"
                if font_name not in pdfmetrics.getRegisteredFontNames():
                    try:
                        pdfmetrics.registerFont(TTFont(font_name, str(p)))
                    except Exception:
                        continue
                return font_name
    return "Helvetica"


def _make_schedule_chart(schedule: List[Dict[str, Any]]) -> Drawing:
    drawing = Drawing(480, 145)
    drawing.add(String(0, 130, "7-Day Irrigation Plan vs Forecast Rainfall (mm)", fontSize=10, fillColor=FOREST_GREEN))
    chart = VerticalBarChart()
    chart.x = 35
    chart.y = 22
    chart.height = 95
    chart.width = 430
    irr_vals = [float(s.get("recommended_mm", 0.0)) for s in schedule[:7]]
    rain_vals = [float(s.get("rain_expected_mm", 0.0)) for s in schedule[:7]]
    if not irr_vals:
        irr_vals = [0.0]
        rain_vals = [0.0]
    chart.data = [irr_vals, rain_vals]
    chart.categoryAxis.categoryNames = [str(s.get("date", ""))[5:] for s in schedule[:7]]
    chart.categoryAxis.labels.fontSize = 8
    chart.valueAxis.valueMin = 0
    max_val = max(max(irr_vals, default=0), max(rain_vals, default=0), 5.0)
    chart.valueAxis.valueMax = round(max_val * 1.25, 0)
    chart.valueAxis.labels.fontSize = 8
    chart.bars[0].fillColor = FOREST_GREEN
    chart.bars[1].fillColor = SOFT_BLUE
    chart.groupSpacing = 12
    chart.barSpacing = 2
    drawing.add(chart)
    # Legend
    drawing.add(String(320, 130, "■ Irrigation (mm)", fontSize=8, fillColor=FOREST_GREEN))
    drawing.add(String(405, 130, "■ Rain (mm)", fontSize=8, fillColor=SOFT_BLUE))
    return drawing


def _t(lang: str, en: str, hi: str, mr: str) -> str:
    if lang == "hi":
        return hi
    if lang == "mr":
        return mr
    return en


def generate_farm_report_pdf(
    output_path: Path,
    farmer: Dict[str, Any],
    farm: Dict[str, Any],
    crop: Dict[str, Any],
    weather: Dict[str, Any],
    soil: Dict[str, Any],
    water: Dict[str, Any],
    analysis: Dict[str, Any],
    schedule: Dict[str, Any],
    language: str = "en",
) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    font_name = _pick_font_for_lang(language)
    use_native = font_name != "Helvetica"
    # If Devanagari font is unavailable on the server, keep readable English labels
    eff_lang = language if use_native else "en"

    doc = SimpleDocTemplate(
        str(output_path),
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title="KisanJal AI Farm Analysis Report",
    )

    styles = getSampleStyleSheet()
    s_title = ParagraphStyle("KJTitle", parent=styles["Title"], fontName=font_name, fontSize=18, textColor=colors.white, alignment=0, spaceAfter=2)
    s_sub = ParagraphStyle("KJSub", parent=styles["Normal"], fontName=font_name, fontSize=9.5, textColor=colors.HexColor("#DCFCE7"))
    s_h2 = ParagraphStyle("KJH2", parent=styles["Heading2"], fontName=font_name, fontSize=11.5, textColor=FOREST_GREEN, spaceBefore=10, spaceAfter=4)
    s_body = ParagraphStyle("KJBody", parent=styles["Normal"], fontName=font_name, fontSize=9, textColor=CHARCOAL, leading=13)
    s_small = ParagraphStyle("KJSmall", parent=styles["Normal"], fontName=font_name, fontSize=7.8, textColor=MUTED, leading=10.5)

    wb = analysis["water_balance"]
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    story: List[Any] = []

    # Header Banner
    banner = Table(
        [[
            Paragraph("KisanJal AI — " + _t(eff_lang, "Personalized Farm & Irrigation Report", "व्यक्तिगत खेत एवं सिंचाई रिपोर्ट", "वैयक्तिक शेत आणि सिंचन अहवाल"), s_title),
        ], [
            Paragraph(f"{_t(eff_lang, 'Generated', 'तैयार किया गया', 'तयार केले')}: {now_str}  |  {_t(eff_lang, 'Language', 'भाषा', 'भाषा')}: {language.upper()}  |  {farm.get('village', '')}, {farm.get('district', '')}, {farm.get('state', '')}", s_sub),
        ]],
        colWidths=[178 * mm],
    )
    banner.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), FOREST_GREEN),
        ("LEFTPADDING", (0, 0), (-1, -1), 14),
        ("RIGHTPADDING", (0, 0), (-1, -1), 14),
        ("TOPPADDING", (0, 0), (0, 0), 12),
        ("BOTTOMPADDING", (0, 1), (0, 1), 10),
        ("ROUNDEDCORNERS", [8, 8, 8, 8]),
    ]))
    story.append(banner)
    story.append(Spacer(1, 8))

    # Executive Recommendation Callout
    rec = analysis["recommendation"]
    rec_bg = LIGHT_GREEN if rec == "Yes" else LIGHT_BLUE if rec == "No" else colors.HexColor("#FEF9C3")
    rec_border = FOREST_GREEN if rec == "Yes" else SOFT_BLUE if rec == "No" else colors.HexColor("#CA8A04")
    callout = Table(
        [[
            Paragraph(f"<b>{_t(eff_lang, 'Irrigation Decision', 'सिंचाई निर्णय', 'सिंचन निर्णय')}:</b> {rec}<br/>"
                      f"<b>{_t(eff_lang, 'Confidence', 'विश्वास स्तर', 'खात्री')}:</b> {int(analysis['confidence']*100)}%", s_body),
            Paragraph(f"<b>{_t(eff_lang, 'Daily Water Need', 'दैनिक पानी आवश्यकता', 'दैनंदिन पाण्याची गरज')}:</b> {wb['gross_irrigation_mm_day']:.1f} mm<br/>"
                      f"({int(round(wb['daily_gross_liters'])):,} L/day)", s_body),
            Paragraph(f"<b>{_t(eff_lang, 'Est. Savings vs Flood', 'बाढ़ की तुलना में बचत', 'पाटपाण्यापेक्षा बचत')}:</b> {wb['potential_savings_pct_vs_flood']:.0f}%<br/>"
                      f"({int(round(schedule.get('weekly_savings_liters', 0))):,} L/week)", s_body),
        ]],
        colWidths=[60 * mm, 60 * mm, 58 * mm],
    )
    callout.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), rec_bg),
        ("BOX", (0, 0), (-1, -1), 1, rec_border),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, BORDER),
        ("PADDING", (0, 0), (-1, -1), 8),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    story.append(callout)

    # Farmer & Farm Profile
    story.append(Paragraph(_t(eff_lang, "1. Farmer, Farm & Crop Profile", "1. किसान, खेत और फसल जानकारी", "1. शेतकरी, शेत आणि पीक माहिती"), s_h2))
    profile_rows = [
        ["Farmer Name", str(farmer.get("name", "")), "Phone", str(farmer.get("phone", ""))],
        ["Location", f"{farm.get('village', '')}, {farm.get('district', '')}", "Coordinates", f"{farm.get('latitude', 0):.4f}, {farm.get('longitude', 0):.4f}"],
        ["Farm Area", f"{farm.get('area_acres', 0)} acres", "Crop & Stage", f"{crop.get('crop_name', '').title()} ({crop.get('growth_stage', '')})"],
        ["Soil Type", str(farm.get("soil_type", "")).replace("_", " ").title(), "Irrigation Method", f"{str(farm.get('irrigation_method', '')).title()} ({int(wb['irrigation_efficiency']*100)}% eff.)"],
        ["Water Source", str(farm.get("water_source", "")).replace("_", " ").title(), "Reported GW Status", str(farm.get("groundwater_status", "")).title()],
    ]
    pt = Table(profile_rows, colWidths=[34 * mm, 55 * mm, 36 * mm, 53 * mm])
    pt.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), LIGHT_GREEN),
        ("BACKGROUND", (2, 0), (2, -1), LIGHT_GREEN),
        ("FONTNAME", (0, 0), (-1, -1), font_name),
        ("FONTSIZE", (0, 0), (-1, -1), 8.2),
        ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
        ("PADDING", (0, 0), (-1, -1), 5),
        ("TEXTCOLOR", (0, 0), (-1, -1), CHARCOAL),
    ]))
    story.append(pt)

    # Weather, Soil & Water Snapshot
    story.append(Paragraph(_t(eff_lang, "2. Weather, Soil (Regional Estimate) & Water Analysis", "2. मौसम, मिट्टी (क्षेत्रीय अनुमान) और जल विश्लेषण", "2. हवामान, जमीन (प्रादेशिक अंदाज) आणि पाणी विश्लेषण"), s_h2))
    cur = weather.get("current", {})
    ws_rows = [
        ["Dimension", "Key Values", "Source / Status"],
        [
            "Weather",
            f"Temp: {cur.get('temperature_c', 0)}°C | Humidity: {cur.get('humidity_pct', 0)}% | Wind: {cur.get('wind_speed_kmh', 0)} km/h | ET0: {cur.get('et0_mm', 0)} mm/d | 7d Rain: {weather.get('expected_rainfall_7d_mm', 0)} mm",
            weather.get("source", "Open-Meteo"),
        ],
        [
            "Soil (Regional)",
            f"{soil.get('texture', '')} | Sand: {soil.get('sand_pct', 0)}% | Clay: {soil.get('clay_pct', 0)}% | pH: {soil.get('ph', 0)} | OC: {soil.get('organic_carbon_pct', 0)}% | WHC: {soil.get('water_holding_mm_per_m', 0)} mm/m",
            soil.get("source", "SoilGrids"),
        ],
        [
            "Water & CGWB",
            f"Source: {water.get('water_source', '')} | Reported: {water.get('farmer_reported_groundwater_status', '')} | CGWB: {water.get('cgwb_regional_context', {}).get('category', '')}",
            water.get("data_label", "Farmer-reported + CGWB"),
        ],
        [
            "Water Balance",
            f"ETc: {wb['etc_mm_day']} mm/d (Kc={wb['kc']}) | Eff. Rain: {wb['effective_rain_mm']} mm | Net: {wb['net_irrigation_mm_day']} mm | Gross: {wb['gross_irrigation_mm_day']} mm",
            "FAO-56 Formula",
        ],
    ]
    wst = Table(ws_rows, colWidths=[30 * mm, 102 * mm, 46 * mm])
    wst.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), FOREST_GREEN),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, -1), font_name),
        ("FONTSIZE", (0, 0), (-1, -1), 7.7),
        ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
        ("PADDING", (0, 0), (-1, -1), 5),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    story.append(wst)

    # 7-Day Irrigation Schedule Table + Chart
    story.append(Paragraph(_t(eff_lang, "3. Recommended 7-Day Irrigation Schedule", "3. अनुशंसित 7-दिवसीय सिंचाई समय-सारणी", "3. शिफारस केलेले 7-दिवसांचे सिंचन वेळापत्रक"), s_h2))
    sched_entries = schedule.get("schedule", [])
    s_rows = [["Date", "Action", "Water (mm)", "Volume (L)", "Rain (mm)", "Reason"]]
    for item in sched_entries[:7]:
        s_rows.append([
            str(item.get("date", "")),
            str(item.get("action", "")).title(),
            f"{float(item.get('recommended_mm', 0)):.1f}",
            f"{int(round(float(item.get('recommended_liters', 0)))):,}",
            f"{float(item.get('rain_expected_mm', 0)):.1f}",
            Paragraph(str(item.get("reason", "")), ParagraphStyle("r", fontName=font_name, fontSize=7, leading=8.5)),
        ])
    st = Table(s_rows, colWidths=[22 * mm, 18 * mm, 19 * mm, 22 * mm, 18 * mm, 79 * mm])
    st.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), SOFT_BLUE),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, -1), font_name),
        ("FONTSIZE", (0, 0), (-1, -1), 7.6),
        ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
        ("PADDING", (0, 0), (-1, -1), 4),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT_BLUE]),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    story.append(st)
    story.append(Spacer(1, 6))
    if sched_entries:
        story.append(_make_schedule_chart(sched_entries))

    # Key Factors & Limitations
    story.append(Paragraph(_t(eff_lang, "4. Key Factors, Assumptions & Limitations", "4. मुख्य कारक, मान्यताएं और सीमाएं", "4. मुख्य घटक, गृहीतके आणि मर्यादा"), s_h2))
    factors_text = "<br/>".join(
        f"• <b>{f.get('factor', '')}:</b> {f.get('detail', '')}" for f in analysis.get("important_factors", [])
    )
    assump_text = "<br/>".join(f"• {a}" for a in wb.get("assumptions", []))
    story.append(Paragraph(factors_text, s_body))
    story.append(Spacer(1, 4))
    story.append(Paragraph(f"<b>Assumptions:</b><br/>{assump_text}", s_small))
    story.append(Spacer(1, 4))
    story.append(Paragraph(
        "<b>Important Transparency Notice:</b> Soil data from ISRIC SoilGrids represents 250 m regional estimates, not live field sensor moisture. "
        "Exact borewell depths are not remotely measured. The Random Forest irrigation classifier is trained on a documented synthetic FAO-56 dataset "
        "and prioritizes crop safety during critical growth stages. Always verify physical soil moisture before pump operation.",
        s_small,
    ))
    story.append(Spacer(1, 6))
    story.append(Paragraph(
        f"KisanJal AI — Smart Irrigation Intelligence  |  Report Timestamp: {now_str}  |  Weather Updated: {weather.get('updated_at', now_str)}",
        ParagraphStyle("foot", fontName=font_name, fontSize=7, textColor=MUTED, alignment=1),
    ))

    doc.build(story)
    return output_path
