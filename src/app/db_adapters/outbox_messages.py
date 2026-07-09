import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import OutboxMessageQueue, OutboxMessageStatus, OutboxMessageType


class OutboxMessageDbAdapter:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create_whatsapp_message(self, *, warmup_id: int, text: str) -> OutboxMessageQueue:
        outbox_message = OutboxMessageQueue(
            type=OutboxMessageType.WHATSAPP_MESSAGE,
            status=OutboxMessageStatus.PENDING,
            payload_json=json.dumps(
                {
                    "warmup_id": warmup_id,
                    "text": text,
                },
                ensure_ascii=False,
            ),
        )
        self.db.add(outbox_message)
        self.db.commit()
        self.db.refresh(outbox_message)
        return outbox_message

    def list_pending(self, *, limit: int) -> list[OutboxMessageQueue]:
        return list(
            self.db.scalars(
                select(OutboxMessageQueue)
                .where(OutboxMessageQueue.status == OutboxMessageStatus.PENDING)
                .order_by(OutboxMessageQueue.created_at, OutboxMessageQueue.id)
                .limit(limit)
            )
        )

    def mark_sending(self, outbox_message: OutboxMessageQueue) -> OutboxMessageQueue:
        outbox_message.status = OutboxMessageStatus.SENDING
        outbox_message.attempts += 1
        self.db.commit()
        self.db.refresh(outbox_message)
        return outbox_message

    def mark_pending(self, outbox_message: OutboxMessageQueue, *, error_message: str) -> OutboxMessageQueue:
        outbox_message.status = OutboxMessageStatus.PENDING
        outbox_message.last_error = error_message
        self.db.commit()
        self.db.refresh(outbox_message)
        return outbox_message

    def commit(self) -> None:
        self.db.commit()

    def rollback(self) -> None:
        self.db.rollback()
