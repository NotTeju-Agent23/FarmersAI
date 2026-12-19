from datetime import date, datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


# --- Auth ---
class RegisterRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    phone: str = Field(..., min_length=10, max_length=15)
    password: str = Field(..., min_length=6, max_length=100)
    preferred_language: str = Field(default="hi", pattern="^(en|hi|mr)$")
    village: str = Field(default="Kamptee", max_length=100)
    district: str = Field(default="Nagpur", max_length=100)
    state: str = Field(default="Maharashtra", max_length=100)
    voice_consent: bool = False
    whatsapp_consent: bool = False


class LoginRequest(BaseModel):
    identifier: str = Field(..., min_length=3, max_length=120)  # phone or email
    password: str = Field(..., min_length=1, max_length=100)


class DemoLoginRequest(BaseModel):
    role: str = Field(..., pattern="^(farmer|admin|seller)$")
    farmer_phone: Optional[str] = None


class UserOut(BaseModel):
    id: int
    phone: str
    email: Optional[str] = None
    role: str
    name: str
    preferred_language: str
    farmer_id: Optional[int] = None
    seller_id: Optional[int] = None
    business_name: Optional[str] = None
    village: str = ""
    district: str = ""
    state: str = "Maharashtra"
    voice_consent: bool = False
    whatsapp_consent: bool = False


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# --- Farmer & Farm ---
class FarmerUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=120)
    preferred_language: Optional[str] = Field(None, pattern="^(en|hi|mr)$")
    village: Optional[str] = Field(None, max_length=100)
    district: Optional[str] = Field(None, max_length=100)
    state: Optional[str] = Field(None, max_length=100)
    voice_consent: Optional[bool] = None
    whatsapp_consent: Optional[bool] = None


class CropCreate(BaseModel):
    crop_name: str = Field(..., min_length=2, max_length=60)
    variety: str = Field(default="", max_length=80)
    growth_stage: str = Field(default="vegetative", pattern="^(initial|vegetative|flowering|fruiting|maturity)$")
    sowing_date: Optional[date] = None
    expected_harvest_date: Optional[date] = None
    is_active: bool = True


class CropOut(BaseModel):
    crop_id: int
    farm_id: int
    crop_name: str
    variety: str
    growth_stage: str
    sowing_date: Optional[date] = None
    expected_harvest_date: Optional[date] = None
    is_active: bool

    class Config:
        from_attributes = True


class FarmCreate(BaseModel):
    name: str = Field(default="My Farm", max_length=120)
    village: str = Field(default="", max_length=100)
    district: str = Field(default="", max_length=100)
    state: str = Field(default="Maharashtra", max_length=100)
    latitude: float = Field(default=21.1458, ge=-90, le=90)
    longitude: float = Field(default=79.0882, ge=-180, le=180)
    area_acres: float = Field(default=2.0, gt=0, le=500)
    soil_type: str = Field(default="black_cotton")
    irrigation_method: str = Field(default="drip")
    water_source: str = Field(default="borewell")
    groundwater_status: str = Field(default="moderate")
    water_notes: str = Field(default="", max_length=500)
    measured_soil_moisture: Optional[float] = Field(None, ge=0, le=100)
    last_irrigated_date: Optional[date] = None


class FarmUpdate(BaseModel):
    name: Optional[str] = Field(None, max_length=120)
    village: Optional[str] = Field(None, max_length=100)
    district: Optional[str] = Field(None, max_length=100)
    state: Optional[str] = Field(None, max_length=100)
    latitude: Optional[float] = Field(None, ge=-90, le=90)
    longitude: Optional[float] = Field(None, ge=-180, le=180)
    area_acres: Optional[float] = Field(None, gt=0, le=500)
    soil_type: Optional[str] = None
    irrigation_method: Optional[str] = None
    water_source: Optional[str] = None
    groundwater_status: Optional[str] = None
    water_notes: Optional[str] = Field(None, max_length=500)
    measured_soil_moisture: Optional[float] = Field(None, ge=0, le=100)
    last_irrigated_date: Optional[date] = None


class FarmOut(BaseModel):
    farm_id: int
    farmer_id: int
    name: str
    village: str
    district: str
    state: str
    latitude: float
    longitude: float
    area_acres: float
    soil_type: str
    irrigation_method: str
    water_source: str
    groundwater_status: str
    water_notes: str
    measured_soil_moisture: Optional[float] = None
    last_irrigated_date: Optional[date] = None
    created_at: datetime
    crops: List[CropOut] = []

    class Config:
        from_attributes = True


# --- Irrigation / ML ---
class IrrigationAnalyzeRequest(BaseModel):
    farm_id: Optional[int] = None
    crop_name: Optional[str] = None
    growth_stage: Optional[str] = None
    area_acres: Optional[float] = Field(None, gt=0, le=500)
    soil_type: Optional[str] = None
    irrigation_method: Optional[str] = None
    water_source: Optional[str] = None
    groundwater_status: Optional[str] = None
    measured_soil_moisture: Optional[float] = Field(None, ge=0, le=100)
    days_since_last_irrigation: Optional[int] = Field(None, ge=0, le=60)
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    language: str = Field(default="en", pattern="^(en|hi|mr)$")


class ScheduleGenerateRequest(BaseModel):
    farm_id: int
    days: int = Field(default=7, ge=3, le=14)


class ScheduleStatusUpdate(BaseModel):
    status: str = Field(..., pattern="^(planned|completed|skipped)$")


# --- Assistant / Telephony ---
class AssistantSessionCreate(BaseModel):
    farm_id: Optional[int] = None
    language: str = Field(default="hi", pattern="^(en|hi|mr)$")
    channel: str = Field(default="web_voice", pattern="^(web_voice|web_text|phone_sim|phone_live)$")
    voice_consent: bool = True


class AssistantMessageRequest(BaseModel):
    conversation_id: int
    message: str = Field(..., min_length=1, max_length=2000)
    language: Optional[str] = Field(None, pattern="^(en|hi|mr)$")


class SimulateCallRequest(BaseModel):
    farm_id: Optional[int] = None
    language: str = Field(default="hi", pattern="^(en|hi|mr)$")
    crop_name: str = "soybean"
    location_text: str = "Nagpur"
    growth_stage: str = "flowering"
    area_acres: float = 3.0
    whatsapp_consent: bool = True


# --- Reports ---
class ReportGenerateRequest(BaseModel):
    farm_id: int
    language: str = Field(default="en", pattern="^(en|hi|mr)$")
    whatsapp_consent: bool = False
    conversation_id: Optional[int] = None


class ReportSendWhatsAppRequest(BaseModel):
    whatsapp_consent: bool = True
    phone_override: Optional[str] = None


# --- Marketplace / Selling Panel ---
class SellerRegisterRequest(BaseModel):
    owner_name: str = Field(..., min_length=2, max_length=120)
    business_name: str = Field(..., min_length=2, max_length=140)
    phone: str = Field(..., min_length=10, max_length=15)
    password: str = Field(..., min_length=6, max_length=100)
    village: str = Field(default="", max_length=100)
    district: str = Field(default="Nagpur", max_length=100)
    state: str = Field(default="Maharashtra", max_length=100)
    delivery_radius_km: int = Field(default=60, ge=5, le=1000)
    service_districts: str = Field(default="", max_length=300)
    description: str = Field(default="", max_length=600)


class SellerProfileUpdate(BaseModel):
    business_name: Optional[str] = Field(None, min_length=2, max_length=140)
    owner_name: Optional[str] = Field(None, min_length=2, max_length=120)
    phone: Optional[str] = Field(None, min_length=10, max_length=20)
    village: Optional[str] = Field(None, max_length=100)
    district: Optional[str] = Field(None, max_length=100)
    state: Optional[str] = Field(None, max_length=100)
    delivery_radius_km: Optional[int] = Field(None, ge=5, le=1000)
    service_districts: Optional[str] = Field(None, max_length=300)
    description: Optional[str] = Field(None, max_length=600)


class ProductCreate(BaseModel):
    title: str = Field(..., min_length=3, max_length=160)
    category: str = Field(
        default="drip_kit",
        pattern="^(drip_kit|sprinkler|pipes|pump|filter_valve|mulch|sensor|accessories)$",
    )
    brand: str = Field(default="", max_length=80)
    description: str = Field(default="", max_length=800)
    price_inr: float = Field(..., gt=0, le=5000000)
    unit: str = Field(default="unit", max_length=40)
    stock_qty: int = Field(default=10, ge=0, le=100000)
    min_order_qty: int = Field(default=1, ge=1, le=1000)
    delivery_available: bool = True
    delivery_fee_inr: float = Field(default=0.0, ge=0, le=50000)
    estimated_delivery_days: int = Field(default=2, ge=1, le=30)
    is_active: bool = True


class ProductUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=3, max_length=160)
    category: Optional[str] = Field(
        None,
        pattern="^(drip_kit|sprinkler|pipes|pump|filter_valve|mulch|sensor|accessories)$",
    )
    brand: Optional[str] = Field(None, max_length=80)
    description: Optional[str] = Field(None, max_length=800)
    price_inr: Optional[float] = Field(None, gt=0, le=5000000)
    unit: Optional[str] = Field(None, max_length=40)
    stock_qty: Optional[int] = Field(None, ge=0, le=100000)
    min_order_qty: Optional[int] = Field(None, ge=1, le=1000)
    delivery_available: Optional[bool] = None
    delivery_fee_inr: Optional[float] = Field(None, ge=0, le=50000)
    estimated_delivery_days: Optional[int] = Field(None, ge=1, le=30)
    is_active: Optional[bool] = None


class DeliveryRequestCreate(BaseModel):
    product_id: int
    quantity: int = Field(default=1, ge=1, le=500)
    delivery_village: str = Field(default="", max_length=100)
    delivery_district: str = Field(default="", max_length=100)
    delivery_state: str = Field(default="Maharashtra", max_length=100)
    delivery_address: str = Field(default="", max_length=500)
    contact_phone: str = Field(..., min_length=10, max_length=20)
    notes: str = Field(default="", max_length=500)


class DeliveryStatusUpdate(BaseModel):
    status: str = Field(..., pattern="^(requested|accepted|dispatched|delivered|cancelled)$")
    seller_note: Optional[str] = Field(None, max_length=500)
