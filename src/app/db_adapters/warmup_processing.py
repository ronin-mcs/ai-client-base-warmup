from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import (
    Message,
    OutboxMessageQueue,
    OutboxMessageStatus,
    OutboxMessageType,
    Warmup,
    WarmupBusinessStatus,
    WarmupProcessingStatus,
)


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
