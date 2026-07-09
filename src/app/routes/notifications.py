from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.database import get_db
from app.db_adapters.notifications import NotificationDbAdapter
from app.models import Notification, NotificationStatus, NotificationType
from app.services.notifications import (
    NotificationNotFoundError,
    list_notifications as list_notifications_service,
    mark_notification_read as mark_notification_read_service,
)


router = APIRouter(prefix="/notifications", tags=["Notifications"])
DbSession = Annotated[Session, Depends(get_db)]


class NotificationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    type: NotificationType
    status: NotificationStatus
    title: str
    message: str
    payload_json: str | None
    campaign_id: int | None
    created_at: datetime
    read_at: datetime | None


@router.get("", response_model=list[NotificationRead])
async def list_notifications(
    db: DbSession,
    status_filter: Annotated[
        NotificationStatus | None,
        Query(alias="status"),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[Notification]:
    return list_notifications_service(
        status=status_filter,
        limit=limit,
        db_adapter=NotificationDbAdapter(db),
    )


@router.post("/{notification_id}/read", response_model=NotificationRead)
async def mark_notification_read(
    notification_id: Annotated[int, Path(gt=0)],
    db: DbSession,
) -> Notification:
    try:
        return mark_notification_read_service(
            notification_id=notification_id,
            db_adapter=NotificationDbAdapter(db),
        )
    except NotificationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification not found",
        ) from exc
