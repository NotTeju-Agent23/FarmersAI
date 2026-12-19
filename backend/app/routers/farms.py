from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.auth import get_current_user
from app.database import get_db
from app.models import Crop, Farm, Farmer, User
from app.schemas import CropCreate, CropOut, FarmCreate, FarmOut, FarmUpdate
from app.services.audit import log_event

router = APIRouter(prefix="/api/v1/farms", tags=["farms"])


def _owned_farmer(user: User, db: Session) -> Farmer:
    farmer = db.query(Farmer).filter(Farmer.user_id == user.id).first()
    if not farmer:
        raise HTTPException(status_code=404, detail="Farmer profile not found.")
    return farmer


def _owned_farm(farm_id: int, user: User, db: Session) -> Farm:
    farm = db.query(Farm).filter(Farm.farm_id == farm_id).first()
    if not farm:
        raise HTTPException(status_code=404, detail="Farm not found.")
    if user.role != "admin" and farm.farmer.user_id != user.id:
        raise HTTPException(status_code=403, detail="Access denied.")
    return farm


@router.get("", response_model=List[FarmOut])
def list_farms(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role == "admin":
        return db.query(Farm).order_by(Farm.farm_id.desc()).all()
    farmer = _owned_farmer(user, db)
    return db.query(Farm).filter(Farm.farmer_id == farmer.farmer_id).order_by(Farm.farm_id.asc()).all()


@router.post("", response_model=FarmOut, status_code=status.HTTP_201_CREATED)
def create_farm(payload: FarmCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    farmer = _owned_farmer(user, db)
    farm = Farm(farmer_id=farmer.farmer_id, **payload.model_dump())
    db.add(farm)
    db.commit()
    db.refresh(farm)
    log_event(db, "farm_created", f"Farm '{farm.name}' added ({farm.area_acres} acres, {farm.district})", actor_user_id=user.id)
    return farm


@router.get("/{farm_id}", response_model=FarmOut)
def get_farm(farm_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _owned_farm(farm_id, user, db)


@router.put("/{farm_id}", response_model=FarmOut)
def update_farm(farm_id: int, payload: FarmUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    farm = _owned_farm(farm_id, user, db)
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(farm, k, v)
    db.commit()
    db.refresh(farm)
    log_event(db, "farm_updated", f"Farm '{farm.name}' updated.", actor_user_id=user.id)
    return farm


@router.delete("/{farm_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_farm(farm_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    farm = _owned_farm(farm_id, user, db)
    db.delete(farm)
    db.commit()
    return None


@router.post("/{farm_id}/crops", response_model=CropOut, status_code=status.HTTP_201_CREATED)
def add_crop(farm_id: int, payload: CropCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    farm = _owned_farm(farm_id, user, db)
    if payload.is_active:
        db.query(Crop).filter(Crop.farm_id == farm.farm_id, Crop.is_active == True).update({"is_active": False})  # noqa: E712
    crop = Crop(farm_id=farm.farm_id, **payload.model_dump())
    db.add(crop)
    db.commit()
    db.refresh(crop)
    log_event(db, "crop_updated", f"Crop '{crop.crop_name}' ({crop.growth_stage}) set on farm '{farm.name}'", actor_user_id=user.id)
    return crop


@router.delete("/{farm_id}/crops/{crop_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_crop(farm_id: int, crop_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _owned_farm(farm_id, user, db)
    crop = db.query(Crop).filter(Crop.crop_id == crop_id, Crop.farm_id == farm_id).first()
    if not crop:
        raise HTTPException(status_code=404, detail="Crop not found.")
    db.delete(crop)
    db.commit()
    return None
