from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Category, Department, HistoryCase
from app.db.session import get_db
from app.services.geo import TALUKA_COORDS

router = APIRouter(prefix="/api", tags=["catalog"])


def category_dict(c: Category) -> dict:
    return {k: getattr(c, k) for k in (
        "category_id", "category", "subcategory", "responsible_department_id", "responsible_department",
        "default_assignee", "sla_days", "sensitive", "identity_hiding", "default_priority",
        "auto_resolution_allowed", "policy_note")}


@router.get("/categories")
def list_categories(db: Session = Depends(get_db)):
    return [category_dict(c) for c in db.scalars(select(Category).order_by(Category.category_id))]


@router.get("/categories/{category_id}")
def get_category(category_id: str, db: Session = Depends(get_db)):
    c = db.get(Category, category_id)
    if not c:
        raise HTTPException(404, f"Category {category_id} not found")
    return category_dict(c)


@router.get("/departments")
def list_departments(db: Session = Depends(get_db)):
    return [{
        "department_id": d.department_id, "department_name": d.department_name, "service_scope": d.service_scope,
        "jurisdiction_type": d.jurisdiction_type, "jurisdiction_talukas": d.jurisdiction_talukas,
        "contact_channel": d.contact_channel, "mock_webhook_id": d.mock_webhook_id,
        "is_real_contact": d.is_real_contact,
    } for d in db.scalars(select(Department).order_by(Department.department_id))]


@router.get("/talukas")
def list_talukas(db: Session = Depends(get_db)):
    """Talukas with approximate map centres and the localities seen in the history data."""
    localities: dict[str, set[str]] = {}
    for taluka, locality in db.execute(select(HistoryCase.taluka, HistoryCase.locality).distinct()):
        localities.setdefault(taluka, set()).add(locality)
    return [{"taluka": t, "lat": lat, "lng": lng, "localities": sorted(localities.get(t, []))}
            for t, (lat, lng) in TALUKA_COORDS.items()]
