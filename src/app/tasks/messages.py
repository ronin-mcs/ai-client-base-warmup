import logging

from app.celery_app import celery_app
from app.database import SessionLocal
from app.db_adapters.whatsapp_messages import WhatsappMessageDbAdapter
from app.messengers.base import MessengerPermanentError, MessengerTransientError
from app.messengers.factory import create_messenger_adapter
from app.services.whatsapp_messages import send_outbox_whatsapp_message_service


logger = logging.getLogger(__name__)
MAX_MESSENGER_SEND_ATTEMPTS = 3


@celery_app.task(name="messages.send_warmup_message", queue="messages")
def send_warmup_message(*, outbox_message_id: int) -> None:
    """Send generated warmup message.

    For now this is a placeholder task. Later it will:
    - load client phone/chat info;
    - send message through WhatsApp/message router;
    - save outgoing message to messages table;
    - advance warmup to the next touch.
    """
    logger.info(
        "send_warmup_message_started outbox_message_id=%s",
        outbox_message_id,
    )
    db = SessionLocal()
    db_adapter = WhatsappMessageDbAdapter(db)
    try:
        send_outbox_whatsapp_message_service(
            outbox_message_id=outbox_message_id,
            db_adapter=db_adapter,
            messenger_adapter=create_messenger_adapter(),
        )
    except MessengerPermanentError as exc:
        db.rollback()
        error_message = _safe_error_message(exc)
        marked_failed = db_adapter.mark_send_failed(
            outbox_message_id=outbox_message_id,
            error_message=error_message,
        )
        logger.error(
            "send_warmup_message_permanent_failure outbox_message_id=%s marked_failed=%s error=%s",
            outbox_message_id,
            marked_failed,
            error_message,
        )
        return
    except MessengerTransientError as exc:
        db.rollback()
        error_message = _safe_error_message(exc)
        attempts = db_adapter.mark_send_retry(
            outbox_message_id=outbox_message_id,
            error_message=error_message,
        )
        if attempts is not None and attempts >= MAX_MESSENGER_SEND_ATTEMPTS:
            marked_failed = db_adapter.mark_send_failed(
                outbox_message_id=outbox_message_id,
                error_message=f"Messenger retries exhausted: {error_message}",
            )
            logger.error(
                "send_warmup_message_retries_exhausted outbox_message_id=%s attempts=%s marked_failed=%s error=%s",
                outbox_message_id,
                attempts,
                marked_failed,
                error_message,
            )
            return
        logger.warning(
            "send_warmup_message_retry_pending outbox_message_id=%s attempts=%s error=%s",
            outbox_message_id,
            attempts,
            error_message,
        )
        return
    except Exception:
        db.rollback()
        db_adapter.mark_send_failed(
            outbox_message_id=outbox_message_id,
            error_message="Unexpected messenger task failure",
        )
        logger.exception("send_warmup_message_failed outbox_message_id=%s", outbox_message_id)
        raise
    finally:
        db.close()


def _safe_error_message(exc: Exception) -> str:
    message = str(exc).strip() or exc.__class__.__name__
    return message[:2000]
