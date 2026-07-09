import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db_adapters.scripts import OfferScriptDbAdapter
from app.database import get_db
from app.models import Category, Offer
from app.services.offer_scripts import EmptyScriptError, update_offer_script


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/categories", tags=["Categories"])
DbSession = Annotated[Session, Depends(get_db)]


class CategoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class CategoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


class OfferCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str | None = None
    script: str | None = None


class OfferRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    category_id: int
    name: str
    description: str | None
    script: str | None


@router.post("", response_model=CategoryRead, status_code=status.HTTP_201_CREATED)
async def create_category(payload: CategoryCreate, db: DbSession) -> Category:
    name = payload.name.strip()
    if not name:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Category name cannot be empty",
        )

    existing_category = db.scalar(select(Category).where(Category.name == name))
    if existing_category is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Category with this name already exists",
        )

    category = Category(name=name)
    db.add(category)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Category with this name already exists",
        ) from exc

    db.refresh(category)
    logger.info("category_created category_id=%s", category.id)
    return category


@router.delete("/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_category(
    category_id: Annotated[int, Path(gt=0)],
    db: DbSession,
) -> None:
    category = db.get(Category, category_id)
    if category is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Category not found",
        )

    offer_exists = db.scalar(select(Offer.id).where(Offer.category_id == category_id).limit(1))
    if offer_exists is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete category while it has offers",
        )

    db.delete(category)
    db.commit()
    logger.info("category_deleted category_id=%s", category_id)


@router.post("/{category_id}/offers", response_model=OfferRead, status_code=status.HTTP_201_CREATED)
async def create_offer(
    category_id: Annotated[int, Path(gt=0)],
    payload: OfferCreate,
    db: DbSession,
) -> Offer:
    category = db.get(Category, category_id)
    if category is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Category not found",
        )

    name = payload.name.strip()
    if not name:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Offer name cannot be empty",
        )
    if payload.script is not None and not payload.script.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Script cannot be empty",
        )

    offer = Offer(
        category_id=category_id,
        name=name,
        description=payload.description,
        script=payload.script,
    )
    db.add(offer)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Offer with this name already exists in this category",
        ) from exc

    db.refresh(offer)
    if payload.script:
        try:
            update_offer_script(
                offer_id=offer.id,
                script=payload.script,
                db_adapter=OfferScriptDbAdapter(db),
            )
        except EmptyScriptError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Script cannot be empty",
            ) from exc
        db.refresh(offer)

    logger.info(
        "offer_created offer_id=%s category_id=%s",
        offer.id,
        category_id,
    )

    return offer
