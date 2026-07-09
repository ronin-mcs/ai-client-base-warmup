from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Notification, NotificationStatus, NotificationType


class NotificationDbAdapter:
    def __init__(self, db: Session) -> None:
        self.db = db

    def list_notifications(
        self,
        *,
        status: NotificationStatus | None,
        limit: int,
    ) -> list[Notification]:
        query = select(Notification).order_by(Notification.created_at.desc()).limit(limit)
        if status is not None:
            query = query.where(Notification.status == status)
        return list(self.db.scalars(query).all())

    def get_notification(self, notification_id: int) -> Notification | None:
        return self.db.get(Notification, notification_id)

    def create_notification(
        self,
        *,
        type: NotificationType,
        title: str,
        message: str,
        payload_json: str | None = None,
        campaign_id: int | None = None,
    ) -> Notification:
        notification = Notification(
            type=type,
            title=title,
            message=message,
            payload_json=payload_json,
            campaign_id=campaign_id,
        )
        self.db.add(notification)
        return notification

    def mark_read(self, notification: Notification) -> Notification:
        notification.status = NotificationStatus.READ
        notification.read_at = datetime.utcnow()
        self.db.commit()
        self.db.refresh(notification)
        return notification
