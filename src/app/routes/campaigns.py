from datetime import datetime, time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.db_adapters.campaign_controls import CampaignControlDbAdapter
from app.models import Campaign, CampaignStatus
from app.routes.common import not_implemented
from app.services.campaign_controls import (
    CampaignNotFoundError,
    CampaignStatusTransitionError,
    pause_campaign as pause_campaign_service,
    resume_campaign as resume_campaign_service,
    start_campaign as start_campaign_service,
    stop_campaign as stop_campaign_service,
)


router = APIRouter(prefix="/campaigns", tags=["Campaigns"])
DbSession = Annotated[Session, Depends(get_db)]


class CampaignSchedule(BaseModel):
    timezone: str = "UTC"
    allowed_weekdays: list[int] = Field(
        default_factory=lambda: [1, 2, 3, 4, 5],
    )
    start_time: time
    end_time: time


class CampaignCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    offer_id: str
    schedule: CampaignSchedule
    messages_per_minute: int = Field(default=10, ge=1)


class CampaignUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    schedule: CampaignSchedule | None = None
    messages_per_minute: int | None = Field(default=None, ge=1)


class CampaignRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    offer_id: int
    status: CampaignStatus
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None
    stopped_at: datetime | None


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_campaign(payload: CampaignCreate) -> None:
    not_implemented()


@router.get("")
async def list_campaigns() -> None:
    not_implemented()


@router.get("/{campaign_id}")
async def get_campaign(
    campaign_id: Annotated[str, Path(min_length=1)],
) -> None:
    not_implemented()


@router.patch("/{campaign_id}")
async def update_campaign(
    campaign_id: Annotated[str, Path(min_length=1)],
    payload: CampaignUpdate,
) -> None:
    not_implemented()


@router.post("/{campaign_id}/start", response_model=CampaignRead)
async def start_campaign(
    campaign_id: Annotated[int, Path(gt=0)],
    db: DbSession,
) -> Campaign:
    try:
        return start_campaign_service(
            campaign_id=campaign_id,
            db_adapter=CampaignControlDbAdapter(db),
        )
    except CampaignNotFoundError as exc:
        raise _campaign_not_found() from exc
    except CampaignStatusTransitionError as exc:
        raise _invalid_status_transition(exc) from exc


@router.post("/{campaign_id}/pause", response_model=CampaignRead)
async def pause_campaign(
    campaign_id: Annotated[int, Path(gt=0)],
    db: DbSession,
) -> Campaign:
    try:
        return pause_campaign_service(
            campaign_id=campaign_id,
            db_adapter=CampaignControlDbAdapter(db),
        )
    except CampaignNotFoundError as exc:
        raise _campaign_not_found() from exc
    except CampaignStatusTransitionError as exc:
        raise _invalid_status_transition(exc) from exc


@router.post("/{campaign_id}/resume", response_model=CampaignRead)
async def resume_campaign(
    campaign_id: Annotated[int, Path(gt=0)],
    db: DbSession,
) -> Campaign:
    try:
        return resume_campaign_service(
            campaign_id=campaign_id,
            db_adapter=CampaignControlDbAdapter(db),
        )
    except CampaignNotFoundError as exc:
        raise _campaign_not_found() from exc
    except CampaignStatusTransitionError as exc:
        raise _invalid_status_transition(exc) from exc


@router.post("/{campaign_id}/stop", response_model=CampaignRead)
async def stop_campaign(
    campaign_id: Annotated[int, Path(gt=0)],
    db: DbSession,
) -> Campaign:
    try:
        return stop_campaign_service(
            campaign_id=campaign_id,
            db_adapter=CampaignControlDbAdapter(db),
        )
    except CampaignNotFoundError as exc:
        raise _campaign_not_found() from exc
    except CampaignStatusTransitionError as exc:
        raise _invalid_status_transition(exc) from exc


def _campaign_not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Campaign not found",
    )


def _invalid_status_transition(exc: CampaignStatusTransitionError) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail={
            "message": "Invalid campaign status transition",
            "current_status": exc.current_status.value,
            "target_status": exc.target_status.value,
            "allowed_from": sorted(status.value for status in exc.allowed_from),
        },
    )
