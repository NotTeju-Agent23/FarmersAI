from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.auth import create_access_token, get_current_user, hash_password, verify_password
from app.config import get_settings
from app.database import get_db
from app.models import Farmer, Farm, SellerProfile, User
from app.schemas import (
    AuthResponse,
    DemoLoginRequest,
    LoginRequest,
    RegisterRequest,
    SellerRegisterRequest,
    UserOut,
)
from app.services.audit import log_event
from app.services.geo_service import match_preset_location

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _to_user_out(user: User) -> UserOut:
    farmer = user.farmer
    if farmer:
        return UserOut(
            id=user.id,
            phone=user.phone,
            email=user.email,
            role=user.role,
            name=farmer.name,
            preferred_language=farmer.preferred_language,
            farmer_id=farmer.farmer_id,
            village=farmer.village,
            district=farmer.district,
            state=farmer.state,
            voice_consent=farmer.voice_consent,
            whatsapp_consent=farmer.whatsapp_consent,
        )
    if user.role == "seller":
        seller = None
        if hasattr(user, "_sa_instance_state") and user._sa_instance_state.session is not None:
            seller = user._sa_instance_state.session.query(SellerProfile).filter(SellerProfile.user_id == user.id).first()
        return UserOut(
            id=user.id,
            phone=user.phone,
            email=user.email,
            role=user.role,
            name=seller.owner_name if seller else "Irrigation Seller",
            preferred_language="en",
            seller_id=seller.seller_id if seller else None,
            business_name=seller.business_name if seller else None,
            village=seller.village if seller else "",
            district=seller.district if seller else "",
            state=seller.state if seller else "Maharashtra",
        )
    return UserOut(
        id=user.id,
        phone=user.phone,
        email=user.email,
        role=user.role,
        name="Platform Administrator",
        preferred_language="en",
    )


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    phone_clean = "".join(c for c in payload.phone if c.isdigit())[-10:]
    if len(phone_clean) < 10:
        raise HTTPException(status_code=400, detail="Please enter a valid 10-digit mobile number.")

    if db.query(User).filter(User.phone == phone_clean).first():
        raise HTTPException(status_code=409, detail="An account with this mobile number already exists.")

    user = User(phone=phone_clean, password_hash=hash_password(payload.password), role="farmer")
    db.add(user)
    db.flush()

    farmer = Farmer(
        user_id=user.id,
        name=payload.name.strip(),
        phone=phone_clean,
        preferred_language=payload.preferred_language,
        village=payload.village.strip(),
        district=payload.district.strip(),
        state=payload.state.strip(),
        voice_consent=payload.voice_consent,
        whatsapp_consent=payload.whatsapp_consent,
    )
    db.add(farmer)
    db.flush()

    # Automatically create starter farm using matched Maharashtra coordinates
    matches = match_preset_location(payload.village) or match_preset_location(payload.district)
    lat = matches[0]["latitude"] if matches else 21.1458
    lon = matches[0]["longitude"] if matches else 79.0882
    starter_farm = Farm(
        farmer_id=farmer.farmer_id,
        name=f"{payload.village or 'Main'} Farm",
        village=payload.village.strip(),
        district=payload.district.strip(),
        state=payload.state.strip(),
        latitude=lat,
        longitude=lon,
        area_acres=2.5,
        soil_type="black_cotton",
        irrigation_method="drip",
        water_source="borewell",
        groundwater_status="moderate",
    )
    db.add(starter_farm)
    db.commit()
    db.refresh(user)

    log_event(db, "farmer_registered", f"New farmer registered: {farmer.name} ({farmer.district})", actor_user_id=user.id)
    token = create_access_token(user.id, user.role)
    return AuthResponse(access_token=token, user=_to_user_out(user))


@router.post("/login", response_model=AuthResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    ident = payload.identifier.strip()
    digits = "".join(c for c in ident if c.isdigit())
    user = None
    if "@" in ident:
        user = db.query(User).filter(User.email == ident.lower()).first()
    elif len(digits) >= 10:
        user = db.query(User).filter(User.phone == digits[-10:]).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid mobile/email or password.")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is deactivated.")
    token = create_access_token(user.id, user.role)
    return AuthResponse(access_token=token, user=_to_user_out(user))


@router.post("/register-seller", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register_seller(payload: SellerRegisterRequest, db: Session = Depends(get_db)):
    phone_clean = "".join(c for c in payload.phone if c.isdigit())[-10:]
    if len(phone_clean) < 10:
        raise HTTPException(status_code=400, detail="Please enter a valid 10-digit mobile number.")

    if db.query(User).filter(User.phone == phone_clean).first():
        raise HTTPException(status_code=409, detail="An account with this mobile number already exists.")

    user = User(phone=phone_clean, password_hash=hash_password(payload.password), role="seller")
    db.add(user)
    db.flush()

    seller = SellerProfile(
        user_id=user.id,
        business_name=payload.business_name.strip(),
        owner_name=payload.owner_name.strip(),
        phone=phone_clean,
        village=payload.village.strip(),
        district=payload.district.strip(),
        state=payload.state.strip(),
        delivery_radius_km=payload.delivery_radius_km,
        service_districts=payload.service_districts.strip() or payload.district.strip(),
        description=payload.description.strip(),
        is_verified=False,
    )
    db.add(seller)
    db.commit()
    db.refresh(user)

    log_event(
        db,
        "seller_registered",
        f"New irrigation seller registered: {seller.business_name} ({seller.district})",
        actor_user_id=user.id,
    )
    token = create_access_token(user.id, user.role)
    return AuthResponse(access_token=token, user=_to_user_out(user))


@router.post("/demo-login", response_model=AuthResponse)
def demo_login(payload: DemoLoginRequest, db: Session = Depends(get_db)):
    if not get_settings().allow_demo_login:
        raise HTTPException(status_code=403, detail="Demo login is disabled in this environment.")
    if payload.role == "admin":
        user = db.query(User).filter(User.role == "admin").first()
    elif payload.role == "seller":
        user = db.query(User).filter(User.role == "seller").order_by(User.id.asc()).first()
    else:
        if payload.farmer_phone:
            user = db.query(User).filter(User.phone == payload.farmer_phone[-10:], User.role == "farmer").first()
        else:
            user = db.query(User).filter(User.role == "farmer").order_by(User.id.asc()).first()
    if not user:
        raise HTTPException(status_code=404, detail="Demo account not found.")
    token = create_access_token(user.id, user.role)
    return AuthResponse(access_token=token, user=_to_user_out(user))


@router.get("/demo-farmers")
def list_demo_farmers(db: Session = Depends(get_db)):
    farmers = db.query(Farmer).order_by(Farmer.farmer_id.asc()).limit(6).all()
    return [
        {
            "farmer_id": f.farmer_id,
            "name": f.name,
            "phone": f.phone,
            "preferred_language": f.preferred_language,
            "village": f.village,
            "district": f.district,
            "state": f.state,
            "primary_crop": f.farms[0].crops[0].crop_name if (f.farms and f.farms[0].crops) else "soybean",
        }
        for f in farmers
    ]


@router.get("/me", response_model=UserOut)
def get_me(user: User = Depends(get_current_user)):
    return _to_user_out(user)
