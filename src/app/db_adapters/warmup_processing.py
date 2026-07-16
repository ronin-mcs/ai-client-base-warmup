import json
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import (
    Message,
    Notification,
    NotificationType,
    OperatorTask,
    OperatorTaskStatus,
    OutboxMessageQueue,
    OutboxMessageStatus,
    OutboxMessageType,
    Warmup,
    WarmupBusinessStatus,
    WarmupProcessingStatus,
)


MIN_SKIP_DELAY_MINUTES = 15


class WarmupProcessingDbAdapter:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_warmup(self, warmup_id: int) -> Warmup | None:
        return self.db.get(Warmup, warmup_id)

    def start_processing(
        self,
        *,
        warmup_id: int,
        processing_token: str,
        locked_until: datetime,
    ) -> bool:
        result = self.db.execute(
            update(Warmup)
            .where(
                Warmup.id == warmup_id,
                Warmup.processing_token == processing_token,
                Warmup.processing_status == WarmupProcessingStatus.QUEUED,
                Warmup.business_status == WarmupBusinessStatus.ACTIVE,
            )
            .values(
                processing_status=WarmupProcessingStatus.PROCESSING,
                locked_until=locked_until,
                processing_attempts=Warmup.processing_attempts + 1,
                last_updated=datetime.utcnow(),
            )
        )
        self.db.commit()
        return result.rowcount == 1

    def mark_processing_retry(
        self,
        *,
        warmup_id: int,
        processing_token: str,
        error_message: str,
        locked_until: datetime,
    ) -> bool:
        result = self.db.execute(
            update(Warmup)
            .where(
                Warmup.id == warmup_id,
                Warmup.processing_token == processing_token,
                Warmup.business_status == WarmupBusinessStatus.ACTIVE,
                Warmup.processing_status.in_(
                    [
                        WarmupProcessingStatus.QUEUED,
                        WarmupProcessingStatus.PROCESSING,
                    ]
                ),
            )
            .values(
                processing_status=WarmupProcessingStatus.QUEUED,
                locked_until=locked_until,
                last_error=error_message,
                last_error_at=datetime.utcnow(),
                last_updated=datetime.utcnow(),
            )
        )
        self.db.commit()
        return result.rowcount == 1

    def mark_processing_failed(
        self,
        *,
        warmup_id: int,
        processing_token: str,
        error_message: str,
    ) -> bool:
        result = self.db.execute(
            update(Warmup)
            .where(
                Warmup.id == warmup_id,
                Warmup.processing_token == processing_token,
                Warmup.business_status == WarmupBusinessStatus.ACTIVE,
                Warmup.processing_status.in_(
                    [
                        WarmupProcessingStatus.QUEUED,
                        WarmupProcessingStatus.PROCESSING,
                    ]
                ),
            )
            .values(
                business_status=WarmupBusinessStatus.FAILED,
                processing_status=WarmupProcessingStatus.IDLE,
                processing_token=None,
                locked_until=None,
                last_error=error_message,
                last_error_at=datetime.utcnow(),
                last_updated=datetime.utcnow(),
            )
        )
        self.db.commit()
        return result.rowcount == 1

    def is_processing_token_current(
        self,
        *,
        warmup_id: int,
        processing_token: str,
    ) -> bool:
        current_token = self.db.scalar(
            select(Warmup.processing_token).where(
                Warmup.id == warmup_id,
                Warmup.processing_status == WarmupProcessingStatus.PROCESSING,
            )
        )
        return current_token == processing_token

    def release_processing(self, *, warmup_id: int, processing_token: str) -> None:
        self.db.execute(
            update(Warmup)
            .where(
                Warmup.id == warmup_id,
                Warmup.processing_token == processing_token,
            )
            .values(
                processing_status=WarmupProcessingStatus.IDLE,
                processing_token=None,
                locked_until=None,
                last_updated=datetime.utcnow(),
            )
        )
        self.db.commit()

    def handoff_to_operator(
        self,
        *,
        warmup: Warmup,
        processing_token: str,
        reason: str | None,
    ) -> OperatorTask | None:
        if warmup.processing_token != processing_token:
            return None

        existing_operator_task = self.db.scalar(
            select(OperatorTask)
            .where(
                OperatorTask.warmup_id == warmup.id,
                OperatorTask.status.in_(
                    [
                        OperatorTaskStatus.OPEN,
                        OperatorTaskStatus.IN_PROGRESS,
                    ]
                ),
            )
            .order_by(OperatorTask.created_at.desc(), OperatorTask.id.desc())
            .limit(1)
        )
        if existing_operator_task is not None:
            warmup.business_status = WarmupBusinessStatus.NEEDS_OPERATOR
            warmup.processing_status = WarmupProcessingStatus.IDLE
            warmup.processing_token = None
            warmup.locked_until = None
            warmup.last_updated = datetime.utcnow()
            self.db.commit()
            self.db.refresh(existing_operator_task)
            return existing_operator_task

        warmup.business_status = WarmupBusinessStatus.NEEDS_OPERATOR
        warmup.processing_status = WarmupProcessingStatus.IDLE
        warmup.processing_token = None
        warmup.locked_until = None
        warmup.last_updated = datetime.utcnow()

        operator_task = OperatorTask(
            warmup_id=warmup.id,
            client_id=warmup.client_id,
            campaign_id=warmup.campaign_id,
            status=OperatorTaskStatus.OPEN,
            reason=reason,
        )
        self.db.add(operator_task)
        self.db.flush()

        notification = Notification(
            type=NotificationType.OPERATOR_TASK_CREATED,
            title="New operator task",
            message=reason or "LLM requested operator handoff",
            payload_json=json.dumps(
                {
                    "operator_task_id": operator_task.id,
                    "warmup_id": warmup.id,
                    "client_id": warmup.client_id,
                    "campaign_id": warmup.campaign_id,
                }
            ),
            campaign_id=warmup.campaign_id,
        )
        self.db.add(notification)
        self.db.commit()
        self.db.refresh(operator_task)
        return operator_task

    def complete_warmup(
        self,
        *,
        warmup: Warmup,
        processing_token: str,
    ) -> bool:
        if warmup.processing_token != processing_token:
            return False

        warmup.business_status = WarmupBusinessStatus.COMPLETED
        warmup.processing_status = WarmupProcessingStatus.IDLE
        warmup.processing_token = None
        warmup.locked_until = None
        warmup.next_touch_id = None
        warmup.next_touch_at = None
        warmup.last_updated = datetime.utcnow()

        self.db.commit()
        return True

    def skip_current_touch(
        self,
        *,
        warmup: Warmup,
        processing_token: str,
    ) -> bool:
        if warmup.processing_token != processing_token:
            return False

        delay_minutes = 0
        if warmup.next_touch is not None:
            delay_minutes = warmup.next_touch.delay_minutes
        delay_minutes = max(delay_minutes, MIN_SKIP_DELAY_MINUTES)

        warmup.processing_status = WarmupProcessingStatus.IDLE
        warmup.processing_token = None
        warmup.locked_until = None
        warmup.next_touch_at = datetime.utcnow() + timedelta(minutes=delay_minutes)
        warmup.last_updated = datetime.utcnow()

        self.db.commit()
        return True

    def list_messages(self, *, warmup_id: int) -> list[Message]:
        return list(
            self.db.scalars(
                select(Message)
                .where(Message.warmup_id == warmup_id)
                .order_by(Message.created_at, Message.id)
            )
        )

    def create_outbox_whatsapp_message(
        self,
        *,
        warmup_id: int,
        text: str,
        processing_token: str,
    ) -> OutboxMessageQueue:
        import json

        outbox_message = OutboxMessageQueue(
            type=OutboxMessageType.WHATSAPP_MESSAGE,
            status=OutboxMessageStatus.PENDING,
            payload_json=json.dumps(
                {
                    "warmup_id": warmup_id,
                    "text": text,
                    "processing_token": processing_token,
                },
                ensure_ascii=False,
            ),
        )
        self.db.add(outbox_message)
        self.db.commit()
        self.db.refresh(outbox_message)
        return outbox_message

    def commit(self) -> None:
        self.db.commit()

    def rollback(self) -> None:
        self.db.rollback()
