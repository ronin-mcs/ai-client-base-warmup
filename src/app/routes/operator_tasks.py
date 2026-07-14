from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.db_adapters.operator_tasks import OperatorTaskDbAdapter
from app.models import OperatorTask, OperatorTaskResolution, OperatorTaskStatus
from app.services.operator_tasks import (
    OperatorTaskConflictError,
    OperatorTaskNotFoundError,
    assign_operator_task as assign_operator_task_service,
    get_operator_task as get_operator_task_service,
    list_operator_tasks as list_operator_tasks_service,
    reassign_operator_task as reassign_operator_task_service,
    resolve_operator_task as resolve_operator_task_service,
)


router = APIRouter(prefix="/operator-tasks", tags=["Operator Tasks"])
DbSession = Annotated[Session, Depends(get_db)]


class OperatorTaskRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    warmup_id: int
    client_id: int
    campaign_id: int
    status: OperatorTaskStatus
    reason: str | None
    assigned_to: str | None
    resolved_by: str | None
    resolution: OperatorTaskResolution | None
    comment: str | None
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None


class AssignOperatorTaskRequest(BaseModel):
    operator_id: str = Field(min_length=1, max_length=255)


class ResolveOperatorTaskRequest(BaseModel):
    operator_id: str = Field(min_length=1, max_length=255)
    resolution: OperatorTaskResolution
    comment: str | None = None


@router.get("", response_model=list[OperatorTaskRead])
async def list_operator_tasks(
    db: DbSession,
    status_filter: Annotated[
        OperatorTaskStatus | None,
        Query(alias="status"),
    ] = None,
    assigned_to: Annotated[str | None, Query(min_length=1, max_length=255)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[OperatorTask]:
    return list_operator_tasks_service(
        status=status_filter,
        assigned_to=assigned_to,
        limit=limit,
        db_adapter=OperatorTaskDbAdapter(db),
    )


@router.get("/{task_id}", response_model=OperatorTaskRead)
async def get_operator_task(
    task_id: Annotated[int, Path(gt=0)],
    db: DbSession,
) -> OperatorTask:
    try:
        return get_operator_task_service(
            task_id=task_id,
            db_adapter=OperatorTaskDbAdapter(db),
        )
    except OperatorTaskNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Operator task not found",
        ) from exc


@router.post("/{task_id}/assign", response_model=OperatorTaskRead)
async def assign_operator_task(
    task_id: Annotated[int, Path(gt=0)],
    payload: AssignOperatorTaskRequest,
    db: DbSession,
) -> OperatorTask:
    try:
        return assign_operator_task_service(
            task_id=task_id,
            operator_id=payload.operator_id,
            db_adapter=OperatorTaskDbAdapter(db),
        )
    except OperatorTaskNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Operator task not found",
        ) from exc
    except OperatorTaskConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Operator task is already assigned or not open",
        ) from exc


@router.post("/{task_id}/reassign", response_model=OperatorTaskRead)
async def reassign_operator_task(
    task_id: Annotated[int, Path(gt=0)],
    payload: AssignOperatorTaskRequest,
    db: DbSession,
) -> OperatorTask:
    try:
        return reassign_operator_task_service(
            task_id=task_id,
            operator_id=payload.operator_id,
            db_adapter=OperatorTaskDbAdapter(db),
        )
    except OperatorTaskNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Operator task not found",
        ) from exc
    except OperatorTaskConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Operator task is not in progress",
        ) from exc


@router.post("/{task_id}/resolve", response_model=OperatorTaskRead)
async def resolve_operator_task(
    task_id: Annotated[int, Path(gt=0)],
    payload: ResolveOperatorTaskRequest,
    db: DbSession,
) -> OperatorTask:
    try:
        return resolve_operator_task_service(
            task_id=task_id,
            operator_id=payload.operator_id,
            resolution=payload.resolution,
            comment=payload.comment,
            db_adapter=OperatorTaskDbAdapter(db),
        )
    except OperatorTaskNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Operator task not found",
        ) from exc
    except OperatorTaskConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Operator task is not in progress",
        ) from exc
