import logging

from app.celery_app import celery_app
from app.database import SessionLocal
from app.db_adapters.whatsapp_messages import WhatsappMessageDbAdapter
from app.messengers.openwa_adapter import OpenWaMessengerAdapter
from app.services.whatsapp_messages import send_outbox_whatsapp_message_service


logger = logging.getLogger(__name__)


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
    try:
        send_outbox_whatsapp_message_service(
            outbox_message_id=outbox_message_id,
            db_adapter=WhatsappMessageDbAdapter(db),
            messenger_adapter=OpenWaMessengerAdapter(),
        )
    except Exception:
        db.rollback()
        logger.exception("send_warmup_message_failed outbox_message_id=%s", outbox_message_id)
        raise
    finally:
        db.close()
