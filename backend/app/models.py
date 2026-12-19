from datetime import datetime, date, timezone
from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    Index,
)
from sqlalchemy.orm import relationship
from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    phone = Column(String(20), unique=True, index=True, nullable=False)
    email = Column(String(120), unique=True, nullable=True, index=True)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(20), nullable=False, default="farmer")  # farmer | admin
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    farmer = relationship("Farmer", back_populates="user", uselist=False, cascade="all, delete-orphan")


class Farmer(Base):
    __tablename__ = "farmers"

    farmer_id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    name = Column(String(120), nullable=False)
    phone = Column(String(20), index=True, nullable=False)
    preferred_language = Column(String(8), default="hi", nullable=False)  # en | hi | mr
    village = Column(String(100), default="", nullable=False)
    district = Column(String(100), default="", nullable=False)
    state = Column(String(100), default="Maharashtra", nullable=False)
    voice_consent = Column(Boolean, default=False, nullable=False)
    whatsapp_consent = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    user = relationship("User", back_populates="farmer")
    farms = relationship("Farm", back_populates="farmer", cascade="all, delete-orphan")
    conversations = relationship("Conversation", back_populates="farmer", cascade="all, delete-orphan")
    reports = relationship("Report", back_populates="farmer", cascade="all, delete-orphan")


class Farm(Base):
    __tablename__ = "farms"

    farm_id = Column(Integer, primary_key=True, index=True)
    farmer_id = Column(Integer, ForeignKey("farmers.farmer_id", ondelete="CASCADE"), index=True, nullable=False)
    name = Column(String(120), default="Main Farm", nullable=False)
    village = Column(String(100), default="", nullable=False)
    district = Column(String(100), default="", nullable=False)
    state = Column(String(100), default="Maharashtra", nullable=False)
    latitude = Column(Float, nullable=False, default=21.1458)
    longitude = Column(Float, nullable=False, default=79.0882)
    area_acres = Column(Float, nullable=False, default=2.0)
    soil_type = Column(String(40), nullable=False, default="black_cotton")  # black_cotton | loamy | clay | sandy_loam | red | alluvial
    irrigation_method = Column(String(40), nullable=False, default="drip")  # drip | sprinkler | furrow | flood
    water_source = Column(String(40), nullable=False, default="borewell")  # borewell | open_well | canal | farm_pond | rainfed
    groundwater_status = Column(String(40), nullable=False, default="moderate")  # abundant | moderate | low | critical | unknown
    water_notes = Column(Text, default="", nullable=False)
    measured_soil_moisture = Column(Float, nullable=True)  # Optional farmer-measured % (never fabricated)
    last_irrigated_date = Column(Date, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    farmer = relationship("Farmer", back_populates="farms")
    crops = relationship("Crop", back_populates="farm", cascade="all, delete-orphan")
    weather_records = relationship("WeatherRecord", back_populates="farm", cascade="all, delete-orphan")
    irrigation_schedules = relationship("IrrigationSchedule", back_populates="farm", cascade="all, delete-orphan")
    reports = relationship("Report", back_populates="farm", cascade="all, delete-orphan")


class Crop(Base):
    __tablename__ = "crops"

    crop_id = Column(Integer, primary_key=True, index=True)
    farm_id = Column(Integer, ForeignKey("farms.farm_id", ondelete="CASCADE"), index=True, nullable=False)
    crop_name = Column(String(60), nullable=False)  # soybean | cotton | wheat | rice | maize | sugarcane | pulses | vegetables
    variety = Column(String(80), default="", nullable=False)
    growth_stage = Column(String(40), nullable=False, default="vegetative")  # initial | vegetative | flowering | fruiting | maturity
    sowing_date = Column(Date, nullable=True)
    expected_harvest_date = Column(Date, nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    farm = relationship("Farm", back_populates="crops")


class Conversation(Base):
    __tablename__ = "conversations"

    conversation_id = Column(Integer, primary_key=True, index=True)
    farmer_id = Column(Integer, ForeignKey("farmers.farmer_id", ondelete="CASCADE"), index=True, nullable=False)
    farm_id = Column(Integer, ForeignKey("farms.farm_id", ondelete="SET NULL"), nullable=True)
    channel = Column(String(24), default="web_voice", nullable=False)  # web_voice | web_text | phone_sim | phone_live
    language = Column(String(8), default="hi", nullable=False)
    transcript_json = Column(JSON, default=list, nullable=False)
    extracted_slots_json = Column(JSON, default=dict, nullable=False)
    summary = Column(Text, default="", nullable=False)
    consent_recorded = Column(Boolean, default=False, nullable=False)
    status = Column(String(20), default="active", nullable=False)  # active | completed
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    farmer = relationship("Farmer", back_populates="conversations")


class Report(Base):
    __tablename__ = "reports"

    report_id = Column(Integer, primary_key=True, index=True)
    farmer_id = Column(Integer, ForeignKey("farmers.farmer_id", ondelete="CASCADE"), index=True, nullable=False)
    farm_id = Column(Integer, ForeignKey("farms.farm_id", ondelete="CASCADE"), index=True, nullable=False)
    language = Column(String(8), default="en", nullable=False)
    file_name = Column(String(200), nullable=False)
    report_url = Column(String(300), nullable=False)
    irrigation_recommendation = Column(String(24), nullable=False)  # Yes | No | Reassess
    confidence = Column(Float, nullable=False, default=0.0)
    estimated_water_liters = Column(Float, nullable=False, default=0.0)  # daily gross liters
    weekly_water_liters = Column(Float, nullable=False, default=0.0)
    potential_savings_pct = Column(Float, nullable=False, default=0.0)
    potential_savings_liters = Column(Float, nullable=False, default=0.0)
    whatsapp_status = Column(String(24), default="not_sent", nullable=False)  # not_sent | simulated | sent | failed
    whatsapp_consent = Column(Boolean, default=False, nullable=False)
    whatsapp_message_id = Column(String(120), nullable=True)
    summary_text = Column(Text, default="", nullable=False)
    analysis_snapshot_json = Column(JSON, default=dict, nullable=False)
    data_sources_json = Column(JSON, default=dict, nullable=False)
    generated_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    farmer = relationship("Farmer", back_populates="reports")
    farm = relationship("Farm", back_populates="reports")


class WeatherRecord(Base):
    __tablename__ = "weather_records"

    weather_id = Column(Integer, primary_key=True, index=True)
    farm_id = Column(Integer, ForeignKey("farms.farm_id", ondelete="CASCADE"), index=True, nullable=False)
    temperature = Column(Float, nullable=False)
    humidity = Column(Float, nullable=False)
    rainfall = Column(Float, nullable=False, default=0.0)
    rainfall_expected_7d = Column(Float, nullable=False, default=0.0)
    wind_speed = Column(Float, nullable=False, default=0.0)
    et0 = Column(Float, nullable=False, default=0.0)
    forecast_json = Column(JSON, default=list, nullable=False)
    source = Column(String(80), nullable=False, default="Open-Meteo")
    is_simulated = Column(Boolean, default=False, nullable=False)
    recorded_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    farm = relationship("Farm", back_populates="weather_records")


class IrrigationSchedule(Base):
    __tablename__ = "irrigation_schedules"

    schedule_id = Column(Integer, primary_key=True, index=True)
    farm_id = Column(Integer, ForeignKey("farms.farm_id", ondelete="CASCADE"), index=True, nullable=False)
    date = Column(Date, nullable=False, index=True)
    recommended_mm = Column(Float, nullable=False, default=0.0)
    recommended_liters = Column(Float, nullable=False, default=0.0)
    rain_expected_mm = Column(Float, nullable=False, default=0.0)
    action = Column(String(20), nullable=False, default="irrigate")  # irrigate | skip | reassess
    reason = Column(Text, nullable=False, default="")
    status = Column(String(20), nullable=False, default="planned")  # planned | completed | skipped
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    farm = relationship("Farm", back_populates="irrigation_schedules")

    __table_args__ = (Index("ix_sched_farm_date", "farm_id", "date"),)


class SystemLog(Base):
    __tablename__ = "system_logs"

    log_id = Column(Integer, primary_key=True, index=True)
    actor_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    event_type = Column(String(60), index=True, nullable=False)
    severity = Column(String(16), default="info", nullable=False)  # info | warning | error
    message = Column(Text, nullable=False)
    metadata_json = Column(JSON, default=dict, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class SellerProfile(Base):
    __tablename__ = "seller_profiles"

    seller_id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    business_name = Column(String(140), nullable=False)
    owner_name = Column(String(120), nullable=False)
    phone = Column(String(20), index=True, nullable=False)
    village = Column(String(100), default="", nullable=False)
    district = Column(String(100), index=True, default="Nagpur", nullable=False)
    state = Column(String(100), default="Maharashtra", nullable=False)
    delivery_radius_km = Column(Integer, default=60, nullable=False)
    service_districts = Column(String(300), default="", nullable=False)  # comma-separated
    description = Column(Text, default="", nullable=False)
    is_verified = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    user = relationship("User")
    products = relationship("IrrigationProduct", back_populates="seller", cascade="all, delete-orphan")
    delivery_requests = relationship("DeliveryRequest", back_populates="seller", cascade="all, delete-orphan")


class IrrigationProduct(Base):
    __tablename__ = "irrigation_products"

    product_id = Column(Integer, primary_key=True, index=True)
    seller_id = Column(Integer, ForeignKey("seller_profiles.seller_id", ondelete="CASCADE"), index=True, nullable=False)
    title = Column(String(160), nullable=False)
    category = Column(String(50), index=True, nullable=False)  # drip_kit | sprinkler | pipes | pump | filter_valve | mulch | sensor | accessories
    brand = Column(String(80), default="", nullable=False)
    description = Column(Text, default="", nullable=False)
    price_inr = Column(Float, nullable=False)
    unit = Column(String(40), default="unit", nullable=False)  # kit / acre / set / roll / piece
    stock_qty = Column(Integer, default=10, nullable=False)
    min_order_qty = Column(Integer, default=1, nullable=False)
    delivery_available = Column(Boolean, default=True, nullable=False)
    delivery_fee_inr = Column(Float, default=0.0, nullable=False)
    estimated_delivery_days = Column(Integer, default=2, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    seller = relationship("SellerProfile", back_populates="products")


class DeliveryRequest(Base):
    __tablename__ = "delivery_requests"

    request_id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("irrigation_products.product_id", ondelete="CASCADE"), index=True, nullable=False)
    seller_id = Column(Integer, ForeignKey("seller_profiles.seller_id", ondelete="CASCADE"), index=True, nullable=False)
    farmer_id = Column(Integer, ForeignKey("farmers.farmer_id", ondelete="CASCADE"), index=True, nullable=False)
    quantity = Column(Integer, default=1, nullable=False)
    total_price_inr = Column(Float, nullable=False, default=0.0)
    delivery_village = Column(String(100), default="", nullable=False)
    delivery_district = Column(String(100), default="", nullable=False)
    delivery_state = Column(String(100), default="Maharashtra", nullable=False)
    delivery_address = Column(Text, default="", nullable=False)
    contact_phone = Column(String(20), nullable=False)
    notes = Column(Text, default="", nullable=False)
    status = Column(String(24), default="requested", nullable=False)  # requested | accepted | dispatched | delivered | cancelled
    seller_note = Column(Text, default="", nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    product = relationship("IrrigationProduct")
    seller = relationship("SellerProfile", back_populates="delivery_requests")
    farmer = relationship("Farmer")
