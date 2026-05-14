"""Category CRUD routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from accountmgmt.api.deps import get_session
from accountmgmt.models.category import Category

router = APIRouter()


class CategoryIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = None
    color_hex: str | None = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None
    color_hex: str | None


@router.get("", response_model=list[CategoryOut])
def list_categories(db: Session = Depends(get_session)) -> list[CategoryOut]:
    return db.query(Category).order_by(Category.name).all()  # type: ignore[return-value]


@router.post("", response_model=CategoryOut, status_code=status.HTTP_201_CREATED)
def create_category(body: CategoryIn, db: Session = Depends(get_session)) -> CategoryOut:
    existing = db.query(Category).filter(Category.name == body.name).first()
    if existing:
        raise HTTPException(status_code=409, detail="Category name already exists")
    cat = Category(name=body.name, description=body.description, color_hex=body.color_hex)
    db.add(cat)
    db.commit()
    db.refresh(cat)
    return cat  # type: ignore[return-value]


@router.put("/{cat_id}", response_model=CategoryOut)
def update_category(
    cat_id: int, body: CategoryIn, db: Session = Depends(get_session)
) -> CategoryOut:
    cat = db.get(Category, cat_id)
    if cat is None:
        raise HTTPException(status_code=404, detail="Category not found")
    cat.name = body.name
    cat.description = body.description
    cat.color_hex = body.color_hex
    db.commit()
    db.refresh(cat)
    return cat  # type: ignore[return-value]


@router.delete("/{cat_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_category(cat_id: int, db: Session = Depends(get_session)) -> None:
    cat = db.get(Category, cat_id)
    if cat is None:
        raise HTTPException(status_code=404, detail="Category not found")
    db.delete(cat)
    db.commit()
