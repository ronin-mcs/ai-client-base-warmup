from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.database import get_db
from app.db_adapters.jobs import JobDbAdapter
from app.models import Job, JobStatus, JobType


router = APIRouter(prefix="/jobs", tags=["Jobs"])
DbSession = Annotated[Session, Depends(get_db)]


class JobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    type: JobType
    status: JobStatus
    offer_id: int | None
    total_count: int
    processed_count: int
    error_message: str | None


@router.get("/{job_id}", response_model=JobRead)
async def get_job(
    job_id: Annotated[int, Path(gt=0)],
    db: DbSession,
) -> Job:
    job = JobDbAdapter(db).get_job(job_id)
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Job not found",
        )

    return job


@router.post("/{job_id}/cancel", response_model=JobRead)
async def cancel_job(
    job_id: Annotated[int, Path(gt=0)],
    db: DbSession,
) -> Job:
    adapter = JobDbAdapter(db)
    job = adapter.get_job(job_id)
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Job not found",
        )

    if job.status in {JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot cancel job with status {job.status}",
        )

    adapter.mark_cancelled(job)
    db.refresh(job)
    return job
