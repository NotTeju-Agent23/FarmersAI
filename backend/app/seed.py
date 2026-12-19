from datetime import date, timedelta
from sqlalchemy.orm import Session
from app.auth import hash_password
from app.models import (
    Conversation,
    Crop,
    DeliveryRequest,
    Farm,
    Farmer,
    IrrigationProduct,
    IrrigationSchedule,
    Report,
    SellerProfile,
    SystemLog,
    User,
)
from app.services.pdf_service import generate_farm_report_pdf
from app.config import REPORTS_DIR
from app.ml.predictor import predict_irrigation
from app.ml.scheduler import generate_smart_schedule
from app.services.weather_service import _build_fallback_weather
from app.services.soil_service import _fallback_soil
from app.services.water_service import analyze_water_availability


def seed_database(db: Session) -> None:
    if db.query(User).count() > 0:
        return

    # 1. Admin account
    admin = User(
        phone="9999999999",
        email="admin@kisanjal.ai",
        password_hash=hash_password("admin123"),
        role="admin",
        is_active=True,
    )
    db.add(admin)
    db.flush()

    # 2. Sample Maharashtra farmers for hackathon demo
    samples = [
        {
            "name": "Rameshwar Deshmukh",
            "phone": "9876543210",
            "lang": "mr",
            "village": "Kamptee",
            "district": "Nagpur",
            "lat": 21.2256,
            "lon": 79.1997,
            "farm_name": "Kamptee East Plot",
            "area": 3.5,
            "soil": "black_cotton",
            "method": "drip",
            "water": "borewell",
            "gw": "moderate",
            "crop": "soybean",
            "variety": "JS-335",
            "stage": "flowering",
            "sowing_days_ago": 42,
        },
        {
            "name": "Sunita Patil",
            "phone": "9822334455",
            "lang": "hi",
            "village": "Wardha",
            "district": "Wardha",
            "lat": 20.7453,
            "lon": 78.6022,
            "farm_name": "Hinganghat Road Farm",
            "area": 5.0,
            "soil": "black_cotton",
            "method": "sprinkler",
            "water": "open_well",
            "gw": "low",
            "crop": "cotton",
            "variety": "Bt Hybrid",
            "stage": "fruiting",
            "sowing_days_ago": 78,
        },
        {
            "name": "Vijay Kulkarni",
            "phone": "9765432109",
            "lang": "en",
            "village": "Niphad",
            "district": "Nashik",
            "lat": 20.0772,
            "lon": 74.1045,
            "farm_name": "Godavari Bank Plot",
            "area": 2.0,
            "soil": "loamy",
            "method": "drip",
            "water": "farm_pond",
            "gw": "moderate",
            "crop": "vegetables",
            "variety": "Tomato Abhinav",
            "stage": "flowering",
            "sowing_days_ago": 35,
        },
    ]

    for idx, s in enumerate(samples):
        u = User(
            phone=s["phone"],
            password_hash=hash_password("farmer123"),
            role="farmer",
            is_active=True,
        )
        db.add(u)
        db.flush()

        farmer = Farmer(
            user_id=u.id,
            name=s["name"],
            phone=s["phone"],
            preferred_language=s["lang"],
            village=s["village"],
            district=s["district"],
            state="Maharashtra",
            voice_consent=True,
            whatsapp_consent=True,
        )
        db.add(farmer)
        db.flush()

        farm = Farm(
            farmer_id=farmer.farmer_id,
            name=s["farm_name"],
            village=s["village"],
            district=s["district"],
            state="Maharashtra",
            latitude=s["lat"],
            longitude=s["lon"],
            area_acres=s["area"],
            soil_type=s["soil"],
            irrigation_method=s["method"],
            water_source=s["water"],
            groundwater_status=s["gw"],
            water_notes="Demo farmer-reported status.",
            last_irrigated_date=date.today() - timedelta(days=4 + idx),
        )
        db.add(farm)
        db.flush()

        crop = Crop(
            farm_id=farm.farm_id,
            crop_name=s["crop"],
            variety=s["variety"],
            growth_stage=s["stage"],
            sowing_date=date.today() - timedelta(days=s["sowing_days_ago"]),
            expected_harvest_date=date.today() + timedelta(days=60),
            is_active=True,
        )
        db.add(crop)
        db.flush()

        # Pre-seed an initial schedule & sample report using deterministic demo baseline
        weather = _build_fallback_weather(s["lat"], s["lon"], "Initial seed baseline snapshot.")
        soil = _fallback_soil(s["lat"], s["lon"], s["soil"], "Initial seed regional profile.")
        water = analyze_water_availability(s["district"], s["water"], s["gw"])
        analysis = predict_irrigation(
            crop_name=s["crop"],
            growth_stage=s["stage"],
            area_acres=s["area"],
            soil_type=s["soil"],
            irrigation_method=s["method"],
            temp_c=weather["current"]["temperature_c"],
            humidity_pct=weather["current"]["humidity_pct"],
            recent_rain_24h_mm=weather["recent_rainfall_24h_mm"],
            expected_rain_24h_mm=weather["forecast_7d"][0]["rain_mm"],
            et0_mm=weather["current"]["et0_mm"],
            days_since_last_irrigation=4 + idx,
            groundwater_status=s["gw"],
        )
        sched = generate_smart_schedule(
            crop_name=s["crop"],
            growth_stage=s["stage"],
            area_acres=s["area"],
            soil_type=s["soil"],
            irrigation_method=s["method"],
            forecast_7d=weather["forecast_7d"],
            recent_rain_24h_mm=weather["recent_rainfall_24h_mm"],
            groundwater_status=s["gw"],
            days=7,
        )
        for item in sched["schedule"]:
            db.add(
                IrrigationSchedule(
                    farm_id=farm.farm_id,
                    date=date.fromisoformat(item["date"]),
                    recommended_mm=item["recommended_mm"],
                    recommended_liters=item["recommended_liters"],
                    rain_expected_mm=item["rain_expected_mm"],
                    action=item["action"],
                    reason=item["reason"],
                    status="planned",
                )
            )

        file_name = f"seed_report_{farm.farm_id}.pdf"
        generate_farm_report_pdf(
            output_path=REPORTS_DIR / file_name,
            farmer={"name": farmer.name, "phone": farmer.phone},
            farm={
                "village": farm.village, "district": farm.district, "state": farm.state,
                "latitude": farm.latitude, "longitude": farm.longitude, "area_acres": farm.area_acres,
                "soil_type": farm.soil_type, "irrigation_method": farm.irrigation_method,
                "water_source": farm.water_source, "groundwater_status": farm.groundwater_status,
            },
            crop={"crop_name": s["crop"], "growth_stage": s["stage"]},
            weather=weather, soil=soil, water=water, analysis=analysis, schedule=sched,
            language="en",
        )
        wb = analysis["water_balance"]
        rep = Report(
            farmer_id=farmer.farmer_id,
            farm_id=farm.farm_id,
            language="en",
            file_name=file_name,
            report_url="/api/v1/reports/__ID__/download",
            irrigation_recommendation=analysis["recommendation"],
            confidence=analysis["confidence"],
            estimated_water_liters=wb["daily_gross_liters"],
            weekly_water_liters=sched["weekly_total_liters"],
            potential_savings_pct=wb["potential_savings_pct_vs_flood"],
            potential_savings_liters=sched["weekly_savings_liters"],
            whatsapp_status="simulated",
            whatsapp_consent=True,
            whatsapp_message_id=f"sim_seed_{farm.farm_id}",
            summary_text=f"{s['crop'].title()} ({s['stage']}) — {analysis['recommendation']} | {int(round(wb['daily_gross_liters'])):,} L/day",
            analysis_snapshot_json={"analysis": analysis, "schedule": sched},
            data_sources_json={"weather": {"source": weather["source"], "is_simulated": True}, "soil": {"source": soil["source"], "is_regional_estimate": True}},
        )
        db.add(rep)
        db.flush()
        rep.report_url = f"/api/v1/reports/{rep.report_id}/download"

        # Sample conversation log
        db.add(
            Conversation(
                farmer_id=farmer.farmer_id,
                farm_id=farm.farm_id,
                channel="phone_sim" if idx == 0 else "web_voice",
                language=s["lang"],
                transcript_json=[
                    {"role": "assistant", "text": "Namaskar! KisanJal AI mein aapka swagat hai. Aap kis fasal ki kheti kar rahe hain?"},
                    {"role": "user", "text": f"I am growing {s['crop']} near {s['village']} ({s['stage']} stage, {s['area']} acres)."},
                    {"role": "assistant", "text": f"Irrigation Advice: {analysis['recommendation']} | Est. Water: {int(round(wb['daily_gross_liters'])):,} L/day ({s['method']})."},
                ],
                extracted_slots_json={"crop_name": s["crop"], "location": s["village"], "growth_stage": s["stage"], "area_acres": s["area"]},
                summary=f"Crop: {s['crop'].title()} ({s['stage']}), Advice: {analysis['recommendation']}, Water: {int(round(wb['daily_gross_liters'])):,} L/day",
                consent_recorded=True,
                status="completed",
            )
        )

    db.add(
        SystemLog(
            actor_user_id=admin.id,
            event_type="platform_seeded",
            severity="info",
            message="KisanJal AI initialized with 3 sample Maharashtra farmers, farms, crops, schedules & demo reports.",
            metadata_json={"demo": True},
        )
    )
    db.commit()


def seed_marketplace(db: Session) -> None:
    """Idempotent marketplace seed so existing databases also get sample irrigation sellers & items."""
    if db.query(SellerProfile).count() > 0:
        return

    sellers_data = [
        {
            "phone": "9811223344",
            "owner_name": "Prakash Bhoyar",
            "business_name": "Vidarbha Drip & Agro Solutions",
            "village": "Kamptee Road",
            "district": "Nagpur",
            "radius": 85,
            "service_districts": "Nagpur, Wardha, Bhandara, Chandrapur, Amravati",
            "description": "Authorized dealer for inline drip kits, HDPE pipes, venturi injectors, and doorstep installation support across Vidarbha.",
            "products": [
                {
                    "title": "1 Acre Inline Drip Irrigation Kit (16mm)",
                    "category": "drip_kit",
                    "brand": "Jain / KisanFlow (Demo)",
                    "description": "Complete 1-acre kit with 16mm inline lateral pipe (400m), screen filter, flush valves, grommets, and take-off connectors. Ideal for soybean, cotton & vegetables.",
                    "price_inr": 8450,
                    "unit": "acre kit",
                    "stock_qty": 24,
                    "delivery_fee_inr": 250,
                    "eta": 2,
                },
                {
                    "title": "Disc Filter + Venturi Fertilizer Injector Combo (2 inch)",
                    "category": "filter_valve",
                    "brand": "HydroGuard",
                    "description": "Heavy-duty 120-mesh disc filter paired with 2-inch venturi fertigation assembly to prevent drip emitter clogging.",
                    "price_inr": 3200,
                    "unit": "set",
                    "stock_qty": 40,
                    "delivery_fee_inr": 150,
                    "eta": 1,
                },
                {
                    "title": "Digital Soil Moisture & pH Probe Meter",
                    "category": "sensor",
                    "brand": "AgriCheck",
                    "description": "Handheld probe meter so farmers can verify topsoil moisture physically before turning irrigation pumps on.",
                    "price_inr": 1150,
                    "unit": "piece",
                    "stock_qty": 55,
                    "delivery_fee_inr": 80,
                    "eta": 2,
                },
            ],
        },
        {
            "phone": "9822001122",
            "owner_name": "Sanjay Kale",
            "business_name": "KrishiJal Sprinkler & Pipe Hub",
            "village": "Hinganghat",
            "district": "Wardha",
            "radius": 70,
            "service_districts": "Wardha, Yavatmal, Nagpur, Akola",
            "description": "Wholesale sprinkler sets, rain guns, and ISI HDPE coils with pickup-van delivery directly to village farm gates.",
            "products": [
                {
                    "title": "Portable Sprinkler Irrigation Set (5 Nozzles + HDPE Pipes)",
                    "category": "sprinkler",
                    "brand": "Netafim / Local Demo",
                    "description": "Covers up to 1.5 acres per shift. Great for soybean, wheat, gram, and groundnut on black cotton soil.",
                    "price_inr": 6900,
                    "unit": "set",
                    "stock_qty": 18,
                    "delivery_fee_inr": 300,
                    "eta": 2,
                },
                {
                    "title": "Long-Range Brass Rain Gun (1.5 inch, 35m Throw)",
                    "category": "sprinkler",
                    "brand": "KisanRain",
                    "description": "Adjustable sector brass rain gun with tripod stand for sugarcane, maize, and quick protective watering.",
                    "price_inr": 4400,
                    "unit": "piece",
                    "stock_qty": 14,
                    "delivery_fee_inr": 180,
                    "eta": 2,
                },
                {
                    "title": "HDPE Mainline Pipe Coil (63mm, 100m, 4 kg/cm²)",
                    "category": "pipes",
                    "brand": "Finolex / Demo",
                    "description": "UV-stabilized flexible HDPE delivery pipe coil suitable for borewell, open well, and farm pond connections.",
                    "price_inr": 5600,
                    "unit": "100m roll",
                    "stock_qty": 30,
                    "delivery_fee_inr": 350,
                    "eta": 3,
                },
            ],
        },
        {
            "phone": "9766554433",
            "owner_name": "Meera Jadhav",
            "business_name": "Sahyadri Solar & Micro-Irrigation",
            "village": "Niphad",
            "district": "Nashik",
            "radius": 100,
            "service_districts": "Nashik, Pune, Ahilyanagar, Jalgaon, Solapur",
            "description": "Micro-irrigation accessories, silver-black mulch sheets, and solar pump kits delivered across North & Western Maharashtra.",
            "products": [
                {
                    "title": "Silver-Black Mulching Sheet Roll (25 Micron, 400m)",
                    "category": "mulch",
                    "brand": "EcoMulch",
                    "description": "Cuts evaporation water loss, suppresses weeds, and protects tomato/onion roots during summer heat.",
                    "price_inr": 2150,
                    "unit": "roll",
                    "stock_qty": 65,
                    "delivery_fee_inr": 120,
                    "eta": 2,
                },
                {
                    "title": "2 HP Portable Solar Submersible Pump Kit",
                    "category": "pump",
                    "brand": "SuryaPump (Demo)",
                    "description": "Low-head DC solar pump unit suited for farm ponds and shallow open wells with basic controller box.",
                    "price_inr": 34500,
                    "unit": "kit",
                    "stock_qty": 5,
                    "delivery_fee_inr": 800,
                    "eta": 4,
                },
            ],
        },
    ]

    first_product = None
    first_seller = None
    for s in sellers_data:
        u = db.query(User).filter(User.phone == s["phone"]).first()
        if not u:
            u = User(phone=s["phone"], password_hash=hash_password("seller123"), role="seller", is_active=True)
            db.add(u)
            db.flush()

        seller = SellerProfile(
            user_id=u.id,
            business_name=s["business_name"],
            owner_name=s["owner_name"],
            phone=s["phone"],
            village=s["village"],
            district=s["district"],
            state="Maharashtra",
            delivery_radius_km=s["radius"],
            service_districts=s["service_districts"],
            description=s["description"],
            is_verified=True,
        )
        db.add(seller)
        db.flush()
        if not first_seller:
            first_seller = seller

        for p in s["products"]:
            prod = IrrigationProduct(
                seller_id=seller.seller_id,
                title=p["title"],
                category=p["category"],
                brand=p["brand"],
                description=p["description"],
                price_inr=p["price_inr"],
                unit=p["unit"],
                stock_qty=p["stock_qty"],
                min_order_qty=1,
                delivery_available=True,
                delivery_fee_inr=p["delivery_fee_inr"],
                estimated_delivery_days=p["eta"],
                is_active=True,
            )
            db.add(prod)
            db.flush()
            if not first_product:
                first_product = prod

    # Seed one sample farmer delivery inquiry so Seller Panel isn't empty on demo launch
    first_farmer = db.query(Farmer).order_by(Farmer.farmer_id.asc()).first()
    if first_farmer and first_product and first_seller:
        db.add(
            DeliveryRequest(
                product_id=first_product.product_id,
                seller_id=first_seller.seller_id,
                farmer_id=first_farmer.farmer_id,
                quantity=2,
                total_price_inr=first_product.price_inr * 2 + first_product.delivery_fee_inr,
                delivery_village=first_farmer.village,
                delivery_district=first_farmer.district,
                delivery_state=first_farmer.state,
                delivery_address="Near Gram Panchayat Water Tank, East Farm Gate",
                contact_phone=first_farmer.phone,
                notes="Need installation guidance for soybean flowering plots.",
                status="requested",
                seller_note="",
            )
        )

    db.add(
        SystemLog(
            event_type="marketplace_seeded",
            severity="info",
            message="Irrigation Marketplace seeded with 3 Maharashtra sellers and 8 irrigation products.",
            metadata_json={"demo": True},
        )
    )
    db.commit()
