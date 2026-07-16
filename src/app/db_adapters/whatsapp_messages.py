import json
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    Campaign,
    CampaignStatus,
    Message,
    MessageDirection,
    Notification,
    NotificationType,
    OutboxMessageQueue,
    OutboxMessageStatus,
    Touch,
    Warmup,
    WarmupBusinessStatus,
    WarmupProcessingStatus,
)


class OutgoingMessageAlreadyExistsError(Exception):
    pass


class WhatsappMessageDbAdapter:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_outbox_message(self, outbox_message_id: int) -> OutboxMessageQueue | None:
        return self.db.get(OutboxMessageQueue, outbox_message_id)

    def get_warmup(self, warmup_id: int) -> Warmup | None:
        return self.db.get(Warmup, warmup_id)

    def parse_payload(self, outbox_message: OutboxMessageQueue) -> dict:
        return json.loads(outbox_message.payload_json)

    def create_outgoing_message(
        self,
        *,
        warmup_id: int,
        client_id: int,
        text: str,
        idempotency_key: str,
    ) -> Message:
        message = Message(
            warmup_id=warmup_id,
            client_id=client_id,
            direction=MessageDirection.OUTGOING,
            text=text,
            idempotency_key=idempotency_key,
        )
        self.db.add(message)
        try:
            self.db.flush()
        except IntegrityError as exc:
            self.db.rollback()
            raise OutgoingMessageAlreadyExistsError(
                f"Outgoing message {idempotency_key} already exists"
            ) from exc
        return message

    def set_external_message_id(self, message: Message, external_message_id: str) -> None:
        message.external_message_id = external_message_id

    def mark_outbox_sent(self, outbox_message: OutboxMessageQueue) -> None:
        outbox_message.status = OutboxMessageStatus.SENT
        outbox_message.sent_at = datetime.utcnow()

    def mark_outbox_failed(self, outbox_message: OutboxMessageQueue, error_message: str) -> None:
        outbox_message.status = OutboxMessageStatus.FAILED
        outbox_message.last_error = error_message

    def mark_outbox_pending(self, outbox_message: OutboxMessageQueue, error_message: str) -> None:
        outbox_message.status = OutboxMessageStatus.PENDING
        outbox_message.last_error = error_message

    def mark_send_failed(
        self,
        *,
        outbox_message_id: int,
        error_message: str,
    ) -> bool:
        outbox_message = self.get_outbox_message(outbox_message_id)
        if outbox_message is None:
            return False

        self.mark_outbox_failed(outbox_message, error_message)
        try:
            payload = self.parse_payload(outbox_message)
            warmup_id = int(payload["warmup_id"])
            processing_token = str(payload.get("processing_token") or "")
        except (KeyError, TypeError, ValueError, json.JSONDecodeError):
            self.db.commit()
            return True

        warmup = self.get_warmup(warmup_id)
        if warmup is not None and self.is_warmup_processing_token_current(
            warmup=warmup,
            processing_token=processing_token,
        ):
            warmup.business_status = WarmupBusinessStatus.FAILED
            warmup.processing_status = WarmupProcessingStatus.IDLE
            warmup.processing_token = None
            warmup.locked_until = None
            warmup.last_error = error_message
            warmup.last_error_at = datetime.utcnow()
            warmup.last_updated = datetime.utcnow()

        self.db.commit()
        return True

    def mark_send_retry(
        self,
        *,
        outbox_message_id: int,
        error_message: str,
    ) -> int | None:
        outbox_message = self.get_outbox_message(outbox_message_id)
        if outbox_message is None:
            return None

        self.mark_outbox_pending(outbox_message, error_message)
        attempts = outbox_message.attempts
        self.db.commit()
        return attempts

    def get_next_touch(self, *, offer_id: int, current_order: int) -> Touch | None:
        return self.db.scalar(
            select(Touch)
            .where(
                Touch.offer_id == offer_id,
                Touch.order_number == current_order + 1,
            )
            .limit(1)
        )

    def advance_warmup_to_next_touch(self, *, warmup: Warmup, touch: Touch) -> None:
        warmup.business_status = WarmupBusinessStatus.ACTIVE
        warmup.next_touch_order = touch.order_number
        warmup.next_touch_id = touch.id
        warmup.next_touch_at = datetime.utcnow() + timedelta(minutes=touch.delay_minutes)

    def mark_warmup_completed(self, warmup: Warmup) -> None:
        warmup.business_status = WarmupBusinessStatus.COMPLETED
        warmup.next_touch_id = None
        warmup.next_touch_at = None

    def is_warmup_processing_token_current(
        self,
        *,
        warmup: Warmup,
        processing_token: str,
    ) -> bool:
        return (
            warmup.processing_status == WarmupProcessingStatus.PROCESSING
            and warmup.processing_token == processing_token
        )

    def release_warmup_processing(self, *, warmup: Warmup, processing_token: str) -> None:
        if warmup.processing_token != processing_token:
            return

        warmup.processing_status = WarmupProcessingStatus.IDLE
        warmup.processing_token = None
        warmup.locked_until = None

    def has_active_warmups(self, campaign_id: int) -> bool:
        self.db.flush()
        active_warmup_id = self.db.scalar(
            select(Warmup.id)
            .where(
                Warmup.campaign_id == campaign_id,
                Warmup.business_status == WarmupBusinessStatus.ACTIVE,
            )
            .limit(1)
        )
        return active_warmup_id is not None

    def mark_campaign_completed(self, campaign: Campaign) -> bool:
        if campaign.status == CampaignStatus.RUNNING:
            campaign.status = CampaignStatus.COMPLETED
            return True
        return False

    def create_campaign_completed_notification(self, campaign: Campaign) -> Notification:
        title = "Campaign completed"
        message = f'Campaign "{campaign.name}" completed'
        notification = Notification(
            type=NotificationType.CAMPAIGN_COMPLETED,
            title=title,
            message=message,
            payload_json=json.dumps({"campaign_id": campaign.id}),
            campaign_id=campaign.id,
        )
        self.db.add(notification)
        return notification

    def flush(self) -> None:
        self.db.flush()

    def commit(self) -> None:
        self.db.commit()

    def rollback(self) -> None:
        self.db.rollback()
