from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Job, JobStatus, JobType


class JobDbAdapter:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_job(self, job_id: int) -> Job | None:
        return self.db.get(Job, job_id)

    def list_pending_jobs(self, *, limit: int) -> list[Job]:
        return list(
            self.db.scalars(
                select(Job)
                .where(Job.status == JobStatus.PENDING)
                .order_by(Job.created_at)
                .limit(limit)
            )
        )

    def create_client_csv_import_job(self, *, offer_id: int, total_count: int, payload_json: str) -> Job:
        job = Job(
            type=JobType.CLIENT_CSV_IMPORT,
            status=JobStatus.PENDING,
            offer_id=offer_id,
            total_count=total_count,
            processed_count=0,
            payload_json=payload_json,
        )
        self.db.add(job)
        self.db.commit()
        self.db.refresh(job)
        return job

    def mark_running(self, job: Job) -> None:
        job.status = JobStatus.RUNNING
        self.db.commit()

    def increment_processed(self, job: Job) -> None:
        job.processed_count += 1
        self.db.commit()

    def mark_completed(self, job: Job) -> None:
        job.status = JobStatus.COMPLETED
        self.db.commit()

    def mark_failed(self, job: Job, error_message: str) -> None:
        job.status = JobStatus.FAILED
        job.error_message = error_message
        self.db.commit()

    def mark_cancelled(self, job: Job) -> None:
        job.status = JobStatus.CANCELLED
        self.db.commit()
