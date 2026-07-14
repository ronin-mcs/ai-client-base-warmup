import logging

from app.db_adapters.whatsapp_messages import (
    OutgoingMessageAlreadyExistsError,
    WhatsappMessageDbAdapter,
)
from app.messengers.base import MessengerAdapter
from app.models import OutboxMessageStatus, Warmup


logger = logging.getLogger(__name__)


class OutboxMessageNotFoundError(Exception):
    pass


class InvalidOutboxMessagePayloadError(Exception):
    pass


def advance_warmup_after_successful_send(
    *,
    warmup: Warmup,
    processing_token: str,
    db_adapter: WhatsappMessageDbAdapter,
) -> None:
    next_touch = db_adapter.get_next_touch(
        offer_id=warmup.offer_id,
        current_order=warmup.next_touch_order,
    )

    if next_touch is not None:
        db_adapter.advance_warmup_to_next_touch(warmup=warmup, touch=next_touch)
        logger.info(
            "warmup_advanced warmup_id=%s campaign_id=%s next_touch_id=%s next_touch_order=%s next_touch_at=%s",
            warmup.id,
            warmup.campaign_id,
            warmup.next_touch_id,
            warmup.next_touch_order,
            warmup.next_touch_at,
        )
    else:
        db_adapter.mark_warmup_completed(warmup)
        logger.info(
            "warmup_completed warmup_id=%s campaign_id=%s",
            warmup.id,
            warmup.campaign_id,
        )

    if not db_adapter.has_active_warmups(warmup.campaign_id):
        campaign_completed = db_adapter.mark_campaign_completed(warmup.campaign)
        if campaign_completed:
            db_adapter.create_campaign_completed_notification(warmup.campaign)
            logger.info(
                "campaign_completed campaign_id=%s notification_created=true",
                warmup.campaign_id,
            )

    db_adapter.release_warmup_processing(
        warmup=warmup,
        processing_token=processing_token,
    )


def send_outbox_whatsapp_message_service(
    *,
    outbox_message_id: int,
    db_adapter: WhatsappMessageDbAdapter,
    messenger_adapter: MessengerAdapter,
) -> None:
    outbox_message = db_adapter.get_outbox_message(outbox_message_id)
    if outbox_message is None:
        logger.info("whatsapp_send_skipped reason=outbox_message_not_found outbox_message_id=%s", outbox_message_id)
        raise OutboxMessageNotFoundError("Outbox message not found")

    if outbox_message.status == OutboxMessageStatus.SENT:
        logger.info("whatsapp_send_skipped reason=outbox_already_sent outbox_message_id=%s", outbox_message_id)
        return

    payload = db_adapter.parse_payload(outbox_message)
    warmup_id = int(payload["warmup_id"])
    text = str(payload["text"])
    processing_token = str(payload.get("processing_token") or "")

    actual_warmup = db_adapter.get_warmup(warmup_id)
    if actual_warmup is None:
        raise InvalidOutboxMessagePayloadError("Warmup not found")

    if processing_token and not db_adapter.is_warmup_processing_token_current(
        warmup=actual_warmup,
        processing_token=processing_token,
    ):
        db_adapter.mark_outbox_failed(
            outbox_message,
            "Warmup processing token is no longer current",
        )
        db_adapter.commit()
        logger.info(
            "whatsapp_send_skipped outbox_message_id=%s warmup_id=%s reason=stale_processing_token",
            outbox_message_id,
            warmup_id,
        )
        return

    idempotency_key = f"outbox_message:{outbox_message_id}"
    try:
        outgoing_message = db_adapter.create_outgoing_message(
            warmup_id=actual_warmup.id,
            client_id=actual_warmup.client_id,
            text=text,
            idempotency_key=idempotency_key,
        )
    except OutgoingMessageAlreadyExistsError:
        logger.info(
            "whatsapp_send_ack_duplicate outbox_message_id=%s idempotency_key=%s",
            outbox_message_id,
            idempotency_key,
        )
        refreshed_outbox_message = db_adapter.get_outbox_message(outbox_message_id)
        if refreshed_outbox_message is not None:
            db_adapter.mark_outbox_sent(refreshed_outbox_message)
            db_adapter.commit()
        return

    db_adapter.mark_outbox_sent(outbox_message)
    advance_warmup_after_successful_send(
        warmup=actual_warmup,
        processing_token=processing_token,
        db_adapter=db_adapter,
    )
    db_adapter.flush()

    send_result = messenger_adapter.send_text(
        provider_channel_id=None,
        chat_id=actual_warmup.client.chat_id,
        text=text,
        idempotency_key=idempotency_key,
    )
    db_adapter.commit()
    try:
        # Best effort only: if this update fails, the message is still considered sent.
        # In the future we may add a recovery job that backfills provider ids
        # by idempotency_key if the WhatsApp provider supports such lookup.
        db_adapter.set_external_message_id(
            outgoing_message,
            send_result.external_message_id,
        )
        db_adapter.commit()
    except Exception:
        db_adapter.rollback()
        logger.exception(
            "whatsapp_external_message_id_update_failed outbox_message_id=%s idempotency_key=%s",
            outbox_message_id,
            idempotency_key,
        )

    logger.info(
        "whatsapp_message_sent outbox_message_id=%s warmup_id=%s idempotency_key=%s external_message_id=%s",
        outbox_message_id,
        actual_warmup.id,
        idempotency_key,
        send_result.external_message_id,
    )
