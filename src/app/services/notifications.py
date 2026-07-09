import logging

from app.db_adapters.notifications import NotificationDbAdapter
from app.models import Notification, NotificationStatus


logger = logging.getLogger(__name__)


class NotificationNotFoundError(Exception):
    pass


def list_notifications(
    *,
    status: NotificationStatus | None,
    limit: int,
    db_adapter: NotificationDbAdapter,
) -> list[Notification]:
    notifications = db_adapter.list_notifications(status=status, limit=limit)
    logger.info(
        "notifications_listed status=%s count=%s limit=%s",
        status,
        len(notifications),
        limit,
    )
    return notifications


def mark_notification_read(
    *,
    notification_id: int,
    db_adapter: NotificationDbAdapter,
) -> Notification:
    notification = db_adapter.get_notification(notification_id)
    if notification is None:
        raise NotificationNotFoundError("Notification not found")

    if notification.status == NotificationStatus.READ:
        logger.info("notification_already_read notification_id=%s", notification_id)
        return notification

    saved_notification = db_adapter.mark_read(notification)
    logger.info("notification_marked_read notification_id=%s", notification_id)
    return saved_notification
