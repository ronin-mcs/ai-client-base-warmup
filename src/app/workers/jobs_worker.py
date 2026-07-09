import argparse
import logging
import os
import time

from app.brokers.rabbitmq import consume_jobs
from app.database import SessionLocal, create_tables
from app.db_adapters.jobs import JobDbAdapter
from app.logging_config import setup_logging
from app.models import JobStatus, JobType
from app.services.client_import_jobs import process_client_csv_import_job


logger = logging.getLogger(__name__)


def process_job(job_id: int) -> None:
    db = SessionLocal()
    try:
        job = JobDbAdapter(db).get_job(job_id)
        if job is None:
            logger.warning("job_not_found job_id=%s", job_id)
            return

        job_type = job.type
        job_status = job.status
    finally:
        db.close()

    if job_status in {
        JobStatus.COMPLETED,
        JobStatus.FAILED,
        JobStatus.CANCELLED,
    }:
        logger.info("job_skipped_terminal_status job_id=%s status=%s", job_id, job_status)
        return

    if job_type == JobType.CLIENT_CSV_IMPORT:
        process_client_csv_import_job(job_id=job_id)
        return

    logger.warning("unknown_job_type job_id=%s type=%s", job_id, job_type)


def run_once(*, limit: int) -> int:
    db = SessionLocal()
    try:
        pending_jobs = [
            (job.id, job.type)
            for job in JobDbAdapter(db).list_pending_jobs(limit=limit)
        ]
    finally:
        db.close()

    for job_id, job_type in pending_jobs:
        process_job(job_id)

    return len(pending_jobs)


def run_forever(*, poll_interval_seconds: float, limit: int) -> None:
    logger.info(
        "jobs_worker_started poll_interval_seconds=%s limit=%s",
        poll_interval_seconds,
        limit,
    )

    while True:
        processed_count = run_once(limit=limit)
        if processed_count == 0:
            time.sleep(poll_interval_seconds)


def run_rabbitmq_consumer(*, prefetch_count: int) -> None:
    consume_jobs(on_job=process_job, prefetch_count=prefetch_count)


def main() -> None:
    parser = argparse.ArgumentParser(description="Process background jobs.")
    parser.add_argument("--once", action="store_true", help="Process pending jobs once and exit.")
    parser.add_argument("--poll-interval", type=float, default=2.0, help="Seconds between polling attempts.")
    parser.add_argument("--limit", type=int, default=10, help="Max jobs to fetch per polling iteration.")
    parser.add_argument(
        "--transport",
        choices=["db", "rabbitmq"],
        default=os.getenv("JOBS_BROKER", "db"),
        help="How the worker receives jobs.",
    )
    parser.add_argument(
        "--prefetch-count",
        type=int,
        default=1,
        help="RabbitMQ messages to prefetch per worker process.",
    )
    args = parser.parse_args()

    setup_logging()
    create_tables()

    if args.once:
        processed_count = run_once(limit=args.limit)
        logger.info("jobs_worker_once_finished processed_count=%s", processed_count)
        return

    if args.transport == "rabbitmq":
        run_rabbitmq_consumer(prefetch_count=args.prefetch_count)
        return

    run_forever(poll_interval_seconds=args.poll_interval, limit=args.limit)


if __name__ == "__main__":
    main()
