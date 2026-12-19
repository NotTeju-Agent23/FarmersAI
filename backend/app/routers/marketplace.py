from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from app.auth import get_current_user
from app.database import get_db
from app.models import DeliveryRequest, Farmer, IrrigationProduct, SellerProfile, User
from app.schemas import (
    DeliveryRequestCreate,
    DeliveryStatusUpdate,
    ProductCreate,
    ProductUpdate,
    SellerProfileUpdate,
)
from app.services.audit import log_event

router = APIRouter(prefix="/api/v1/marketplace", tags=["marketplace"])

CATEGORIES = [
    {"key": "drip_kit", "label": "Drip Irrigation Kits"},
    {"key": "sprinkler", "label": "Sprinklers & Rain Guns"},
    {"key": "pipes", "label": "HDPE / PVC Pipes & Laterals"},
    {"key": "pump", "label": "Solar & Water Pumps"},
    {"key": "filter_valve", "label": "Filters, Venturi & Valves"},
    {"key": "mulch", "label": "Mulching Sheets"},
    {"key": "sensor", "label": "Soil Moisture Meters"},
    {"key": "accessories", "label": "Fittings & Accessories"},
]


def _serialize_seller(s: SellerProfile) -> dict:
    return {
        "seller_id": s.seller_id,
        "business_name": s.business_name,
        "owner_name": s.owner_name,
        "phone": s.phone,
        "village": s.village,
        "district": s.district,
        "state": s.state,
        "delivery_radius_km": s.delivery_radius_km,
        "service_districts": [d.strip() for d in (s.service_districts or "").split(",") if d.strip()],
        "service_districts_raw": s.service_districts,
        "description": s.description,
        "is_verified": s.is_verified,
        "created_at": s.created_at.isoformat(),
    }


def _serialize_product(p: IrrigationProduct, match_district: str = "") -> dict:
    s = p.seller
    dist_l = match_district.strip().lower()
    serviced = [d.strip().lower() for d in (s.service_districts or "").split(",") if d.strip()]
    local_match = bool(dist_l and (dist_l == (s.district or "").lower() or dist_l in serviced))
    return {
        "product_id": p.product_id,
        "seller_id": p.seller_id,
        "title": p.title,
        "category": p.category,
        "brand": p.brand,
        "description": p.description,
        "price_inr": p.price_inr,
        "unit": p.unit,
        "stock_qty": p.stock_qty,
        "min_order_qty": p.min_order_qty,
        "delivery_available": p.delivery_available,
        "delivery_fee_inr": p.delivery_fee_inr,
        "estimated_delivery_days": p.estimated_delivery_days,
        "is_active": p.is_active,
        "local_match": local_match,
        "created_at": p.created_at.isoformat(),
        "seller": _serialize_seller(s),
    }


def _serialize_request(r: DeliveryRequest) -> dict:
    return {
        "request_id": r.request_id,
        "product_id": r.product_id,
        "product_title": r.product.title if r.product else "Item",
        "product_category": r.product.category if r.product else "",
        "unit": r.product.unit if r.product else "unit",
        "unit_price_inr": r.product.price_inr if r.product else 0.0,
        "delivery_fee_inr": r.product.delivery_fee_inr if r.product else 0.0,
        "seller_id": r.seller_id,
        "seller_business_name": r.seller.business_name if r.seller else "",
        "seller_owner_name": r.seller.owner_name if r.seller else "",
        "seller_phone": r.seller.phone if r.seller else "",
        "seller_district": r.seller.district if r.seller else "",
        "farmer_id": r.farmer_id,
        "farmer_name": r.farmer.name if r.farmer else "",
        "quantity": r.quantity,
        "total_price_inr": r.total_price_inr,
        "delivery_village": r.delivery_village,
        "delivery_district": r.delivery_district,
        "delivery_state": r.delivery_state,
        "delivery_address": r.delivery_address,
        "contact_phone": r.contact_phone,
        "notes": r.notes,
        "status": r.status,
        "seller_note": r.seller_note,
        "created_at": r.created_at.isoformat(),
        "updated_at": r.updated_at.isoformat(),
    }


def _require_seller(user: User, db: Session) -> SellerProfile:
    if user.role != "seller":
        raise HTTPException(status_code=403, detail="Seller account required for this action.")
    seller = db.query(SellerProfile).filter(SellerProfile.user_id == user.id).first()
    if not seller:
        raise HTTPException(status_code=404, detail="Seller profile not found.")
    return seller


@router.get("/categories")
def list_categories():
    return {"categories": CATEGORIES}


@router.get("/products")
def list_products(
    q: str = Query(default=""),
    category: Optional[str] = Query(default=None),
    district: str = Query(default=""),
    delivery_only: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    query = db.query(IrrigationProduct).join(SellerProfile).filter(IrrigationProduct.is_active == True)  # noqa: E712
    if category and category != "all":
        query = query.filter(IrrigationProduct.category == category)
    if delivery_only:
        query = query.filter(IrrigationProduct.delivery_available == True)  # noqa: E712

    rows = query.order_by(IrrigationProduct.created_at.desc()).all()
    ql = q.strip().lower()
    items = []
    for p in rows:
        if ql and not (
            ql in p.title.lower()
            or ql in (p.brand or "").lower()
            or ql in (p.description or "").lower()
            or ql in (p.seller.business_name or "").lower()
            or ql in (p.seller.district or "").lower()
        ):
            continue
        items.append(_serialize_product(p, match_district=district))

    # Show local district matches first
    if district.strip():
        items.sort(key=lambda x: (0 if x["local_match"] else 1, x["estimated_delivery_days"]))
    return {"products": items, "count": len(items)}


@router.get("/sellers")
def list_sellers(district: str = Query(default=""), db: Session = Depends(get_db)):
    rows = db.query(SellerProfile).order_by(SellerProfile.created_at.desc()).all()
    dl = district.strip().lower()
    result = []
    for s in rows:
        if dl:
            serviced = [d.strip().lower() for d in (s.service_districts or "").split(",") if d.strip()]
            if dl not in (s.district or "").lower() and dl not in serviced:
                continue
        item = _serialize_seller(s)
        item["active_products_count"] = sum(1 for p in s.products if p.is_active)
        result.append(item)
    return {"sellers": result}


@router.get("/sellers/me")
def get_my_seller_panel(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    seller = _require_seller(user, db)
    products = (
        db.query(IrrigationProduct)
        .filter(IrrigationProduct.seller_id == seller.seller_id)
        .order_by(IrrigationProduct.created_at.desc())
        .all()
    )
    orders = (
        db.query(DeliveryRequest)
        .filter(DeliveryRequest.seller_id == seller.seller_id)
        .order_by(DeliveryRequest.created_at.desc())
        .all()
    )
    return {
        "profile": _serialize_seller(seller),
        "products": [_serialize_product(p) for p in products],
        "requests": [_serialize_request(r) for r in orders],
        "stats": {
            "active_listings": sum(1 for p in products if p.is_active),
            "total_requests": len(orders),
            "pending_requests": sum(1 for r in orders if r.status == "requested"),
            "delivered_count": sum(1 for r in orders if r.status == "delivered"),
            "total_order_value_inr": round(sum(r.total_price_inr for r in orders if r.status != "cancelled"), 0),
        },
    }


@router.put("/sellers/me")
def update_my_seller_profile(
    payload: SellerProfileUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    seller = _require_seller(user, db)
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(seller, k, v.strip() if isinstance(v, str) else v)
    db.commit()
    db.refresh(seller)
    log_event(db, "seller_profile_updated", f"Seller '{seller.business_name}' updated profile.", actor_user_id=user.id)
    return _serialize_seller(seller)


@router.post("/products", status_code=status.HTTP_201_CREATED)
def create_product(
    payload: ProductCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    seller = _require_seller(user, db)
    product = IrrigationProduct(seller_id=seller.seller_id, **payload.model_dump())
    db.add(product)
    db.commit()
    db.refresh(product)
    log_event(
        db,
        "product_listed",
        f"Seller '{seller.business_name}' listed '{product.title}' (₹{product.price_inr:.0f}/{product.unit})",
        actor_user_id=user.id,
    )
    return _serialize_product(product)


@router.put("/products/{product_id}")
def update_product(
    product_id: int,
    payload: ProductUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    seller = _require_seller(user, db)
    product = db.query(IrrigationProduct).filter(
        IrrigationProduct.product_id == product_id,
        IrrigationProduct.seller_id == seller.seller_id,
    ).first()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(product, k, v)
    db.commit()
    db.refresh(product)
    return _serialize_product(product)


@router.delete("/products/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_product(
    product_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    seller = _require_seller(user, db)
    product = db.query(IrrigationProduct).filter(
        IrrigationProduct.product_id == product_id,
        IrrigationProduct.seller_id == seller.seller_id,
    ).first()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found.")
    db.delete(product)
    db.commit()
    return None


@router.post("/requests", status_code=status.HTTP_201_CREATED)
def create_delivery_request(
    payload: DeliveryRequestCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    farmer = db.query(Farmer).filter(Farmer.user_id == user.id).first()
    if not farmer:
        raise HTTPException(status_code=403, detail="Please sign in with a farmer account to request delivery.")

    product = db.query(IrrigationProduct).filter(
        IrrigationProduct.product_id == payload.product_id,
        IrrigationProduct.is_active == True,  # noqa: E712
    ).first()
    if not product:
        raise HTTPException(status_code=404, detail="Irrigation product not found or unavailable.")

    if payload.quantity < product.min_order_qty:
        raise HTTPException(
            status_code=400,
            detail=f"Minimum order quantity for this item is {product.min_order_qty} {product.unit}(s).",
        )

    delivery_fee = product.delivery_fee_inr if product.delivery_available else 0.0
    total = round(product.price_inr * payload.quantity + delivery_fee, 2)

    req = DeliveryRequest(
        product_id=product.product_id,
        seller_id=product.seller_id,
        farmer_id=farmer.farmer_id,
        quantity=payload.quantity,
        total_price_inr=total,
        delivery_village=payload.delivery_village.strip() or farmer.village,
        delivery_district=payload.delivery_district.strip() or farmer.district,
        delivery_state=payload.delivery_state.strip() or farmer.state,
        delivery_address=payload.delivery_address.strip(),
        contact_phone=payload.contact_phone.strip(),
        notes=payload.notes.strip(),
        status="requested",
    )
    db.add(req)
    db.commit()
    db.refresh(req)

    log_event(
        db,
        "delivery_requested",
        f"Farmer {farmer.name} requested {req.quantity}× '{product.title}' from {product.seller.business_name} ({req.delivery_district})",
        actor_user_id=user.id,
        metadata={"request_id": req.request_id, "total_inr": total},
    )
    return _serialize_request(req)


@router.get("/requests/mine")
def list_my_requests(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role == "admin":
        rows = db.query(DeliveryRequest).order_by(DeliveryRequest.created_at.desc()).limit(50).all()
        return [_serialize_request(r) for r in rows]
    farmer = db.query(Farmer).filter(Farmer.user_id == user.id).first()
    if not farmer:
        return []
    rows = (
        db.query(DeliveryRequest)
        .filter(DeliveryRequest.farmer_id == farmer.farmer_id)
        .order_by(DeliveryRequest.created_at.desc())
        .all()
    )
    return [_serialize_request(r) for r in rows]


@router.get("/requests/incoming")
def list_incoming_requests(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    seller = _require_seller(user, db)
    rows = (
        db.query(DeliveryRequest)
        .filter(DeliveryRequest.seller_id == seller.seller_id)
        .order_by(DeliveryRequest.created_at.desc())
        .all()
    )
    return [_serialize_request(r) for r in rows]


@router.patch("/requests/{request_id}/status")
def update_delivery_status(
    request_id: int,
    payload: DeliveryStatusUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    seller = _require_seller(user, db)
    req = db.query(DeliveryRequest).filter(
        DeliveryRequest.request_id == request_id,
        DeliveryRequest.seller_id == seller.seller_id,
    ).first()
    if not req:
        raise HTTPException(status_code=404, detail="Delivery request not found.")
    req.status = payload.status
    if payload.seller_note is not None:
        req.seller_note = payload.seller_note.strip()
    db.commit()
    db.refresh(req)

    log_event(
        db,
        "delivery_status_updated",
        f"Order #{req.request_id} marked '{req.status}' by {seller.business_name}",
        actor_user_id=user.id,
    )
    return _serialize_request(req)
