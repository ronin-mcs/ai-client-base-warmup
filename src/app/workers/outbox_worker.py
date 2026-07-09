import argparse
import logging
import time

from app.database import SessionLocal, create_tables
from app.db_adapters.outbox_messages import OutboxMessageDbAdapter
from app.logging_config import setup_logging
from app.tasks.messages import send_warmup_message


logger = logging.getLogger(__name__)


def run_once(*, limit: int) -> int:
    db = SessionLocal()
    enqueued_count = 0

    try:
        db_adapter = OutboxMessageDbAdapter(db)
        pending_messages = db_adapter.list_pending(limit=limit)

        for outbox_message in pending_messages:
            db_adapter.mark_sending(outbox_message)
            try:
                send_warmup_message.apply_async(
                    kwargs={"outbox_message_id": outbox_message.id},
                    queue="messages",
                )
            except Exception as exc:
                db_adapter.mark_pending(outbox_message, error_message=str(exc))
                logger.exception(
                    "outbox_message_enqueue_failed outbox_message_id=%s",
                    outbox_message.id,
                )
                continue

            logger.info(
                "outbox_message_enqueued outbox_message_id=%s queue=messages",
                outbox_message.id,
            )
            enqueued_count += 1

        return enqueued_count
    except Exception:
        db.rollback()
        logger.exception("outbox_worker_run_once_failed")
        raise
    finally:
        db.close()


def run_forever(*, poll_interval_seconds: float, limit: int) -> None:
    logger.info(
        "outbox_worker_started poll_interval_seconds=%s limit=%s",
        poll_interval_seconds,
        limit,
    )

    while True:
        enqueued_count = run_once(limit=limit)
        if enqueued_count == 0:
            time.sleep(poll_interval_seconds)


def main() -> None:
    parser = argparse.ArgumentParser(description="Enqueue pending outbox messages.")
    parser.add_argument("--once", action="store_true", help="Enqueue pending messages once and exit.")
    parser.add_argument("--poll-interval", type=float, default=2.0, help="Seconds between polling attempts.")
    parser.add_argument("--limit", type=int, default=100, help="Max outbox messages per polling iteration.")
    args = parser.parse_args()

    setup_logging()
    create_tables()

    if args.once:
        enqueued_count = run_once(limit=args.limit)
        logger.info("outbox_worker_once_finished enqueued_count=%s", enqueued_count)
        return

    run_forever(poll_interval_seconds=args.poll_interval, limit=args.limit)


if __name__ == "__main__":
    main()
