"""Scheduler worker.

This worker will be responsible for finding warmups that are ready for the next
touch and sending them to background processing through Celery/RabbitMQ.

Planned flow:

1. Find campaigns with status = running.
2. Find warmups for these campaigns where:
   - business_status = active
   - next_touch_at <= now
3. Prepare warmup if needed:
   - assign agent_id if missing
   - assign next_touch_id / next_touch_at if missing
4. If warmup is ready, enqueue it for processing.

In the MVP implementation this file will become the Scheduler entrypoint.
Celery will use RabbitMQ as a broker, so this worker will not call RabbitMQ
directly. Celery will hide the low-level queue operations.
"""

import argparse
import logging
import time
from datetime import datetime, timedelta
from uuid import uuid4

from app.database import SessionLocal, create_tables
from app.db_adapters.scheduler import SchedulerDbAdapter
from app.db_adapters.warmups import WarmupDbAdapter
from app.logging_config import setup_logging
from app.services.warmups import prepare_warmup_if_needed
from app.tasks.warmups import process_warmup_touch


logger = logging.getLogger(__name__)
WARMUP_CLAIM_TTL_MINUTES = 30


def run_once(*, limit: int = 100) -> int:
    """Find due warmups and enqueue them.

    Returns the number of warmups scheduled for processing.
    """
    db = SessionLocal()
    try:
        scheduler_db = SchedulerDbAdapter(db)
        warmup_db = WarmupDbAdapter(db)

        running_campaigns = scheduler_db.list_running_campaigns()
        running_campaign_ids = [campaign.id for campaign in running_campaigns]

        logger.info(
            "scheduler_worker_running_campaigns_found count=%s campaign_ids=%s",
            len(running_campaigns),
            running_campaign_ids,
        )

        candidate_warmups = scheduler_db.list_candidate_warmups(
            campaign_ids=running_campaign_ids,
            now=datetime.utcnow(),
            limit=limit,
        )

        logger.info(
            "scheduler_worker_candidate_warmups_found count=%s warmup_ids=%s",
            len(candidate_warmups),
            [warmup.id for warmup in candidate_warmups],
        )

        scheduled_count = 0
        for warmup in candidate_warmups:
            preparation_result = prepare_warmup_if_needed(
                warmup=warmup,
                db_adapter=warmup_db,
            )

            if not preparation_result.is_ready:
                continue

            if warmup.next_touch_at is not None and warmup.next_touch_at <= datetime.utcnow():
                now = datetime.utcnow()
                processing_token = str(uuid4())
                claim_was_created = scheduler_db.claim_warmup_for_processing(
                    warmup_id=warmup.id,
                    now=now,
                    locked_until=now + timedelta(minutes=WARMUP_CLAIM_TTL_MINUTES),
                    processing_token=processing_token,
                )

                if not claim_was_created:
                    logger.info(
                        "scheduler_worker_warmup_claim_skipped warmup_id=%s reason=already_claimed",
                        warmup.id,
                    )
                    continue

                try:
                    process_warmup_touch.delay(warmup.id, processing_token)
                except Exception:
                    scheduler_db.release_warmup_claim(
                        warmup_id=warmup.id,
                        processing_token=processing_token,
                    )
                    logger.exception(
                        "scheduler_worker_warmup_enqueue_failed warmup_id=%s",
                        warmup.id,
                    )
                    raise

                logger.info(
                    "scheduler_worker_warmup_enqueued warmup_id=%s processing_token=%s",
                    warmup.id,
                    processing_token,
                )
                scheduled_count += 1

        return scheduled_count
    except Exception:
        db.rollback()
        logger.exception("scheduler_worker_run_once_failed")
        raise
    finally:
        db.close()


def run_forever(*, poll_interval_seconds: float, limit: int) -> None:
    logger.info(
        "scheduler_worker_started poll_interval_seconds=%s limit=%s",
        poll_interval_seconds,
        limit,
    )

    while True:
        scheduled_count = run_once(limit=limit)
        if scheduled_count == 0:
            time.sleep(poll_interval_seconds)


def main() -> None:
    parser = argparse.ArgumentParser(description="Schedule due warmups for processing.")
    parser.add_argument(
        "--once",
        action="store_true",
        help="Check due warmups once and exit.",
    )
    parser.add_argument(
        "--poll-interval",
        type=float,
        default=2.0,
        help="Seconds between polling attempts when no warmups were scheduled.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=100,
        help="Max warmups to inspect per polling iteration.",
    )
    args = parser.parse_args()

    setup_logging()
    create_tables()

    if args.once:
        scheduled_count = run_once(limit=args.limit)
        logger.info("scheduler_worker_once_finished scheduled_count=%s", scheduled_count)
        return

    run_forever(
        poll_interval_seconds=args.poll_interval,
        limit=args.limit,
    )


if __name__ == "__main__":
    main()
