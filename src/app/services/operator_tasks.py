import logging

from app.db_adapters.operator_tasks import OperatorTaskDbAdapter
from app.models import OperatorTask, OperatorTaskResolution, OperatorTaskStatus


logger = logging.getLogger(__name__)


class OperatorTaskNotFoundError(Exception):
    pass


class OperatorTaskConflictError(Exception):
    pass


def list_operator_tasks(
    *,
    status: OperatorTaskStatus | None,
    assigned_to: str | None,
    limit: int,
    db_adapter: OperatorTaskDbAdapter,
) -> list[OperatorTask]:
    tasks = db_adapter.list_operator_tasks(
        status=status,
        assigned_to=assigned_to,
        limit=limit,
    )
    logger.info(
        "operator_tasks_listed status=%s assigned_to=%s count=%s limit=%s",
        status,
        assigned_to,
        len(tasks),
        limit,
    )
    return tasks


def get_operator_task(
    *,
    task_id: int,
    db_adapter: OperatorTaskDbAdapter,
) -> OperatorTask:
    task = db_adapter.get_operator_task(task_id)
    if task is None:
        raise OperatorTaskNotFoundError("Operator task not found")
    return task


def assign_operator_task(
    *,
    task_id: int,
    operator_id: str,
    db_adapter: OperatorTaskDbAdapter,
) -> OperatorTask:
    if db_adapter.get_operator_task(task_id) is None:
        raise OperatorTaskNotFoundError("Operator task not found")

    assigned = db_adapter.assign_open_task(
        task_id=task_id,
        operator_id=operator_id,
    )
    if not assigned:
        raise OperatorTaskConflictError("Operator task is already assigned or not open")

    task = get_operator_task(task_id=task_id, db_adapter=db_adapter)
    logger.info(
        "operator_task_assigned task_id=%s operator_id=%s",
        task_id,
        operator_id,
    )
    return task


def reassign_operator_task(
    *,
    task_id: int,
    operator_id: str,
    db_adapter: OperatorTaskDbAdapter,
) -> OperatorTask:
    if db_adapter.get_operator_task(task_id) is None:
        raise OperatorTaskNotFoundError("Operator task not found")

    reassigned = db_adapter.reassign_in_progress_task(
        task_id=task_id,
        operator_id=operator_id,
    )
    if not reassigned:
        raise OperatorTaskConflictError("Operator task is not in progress")

    task = get_operator_task(task_id=task_id, db_adapter=db_adapter)
    logger.info(
        "operator_task_reassigned task_id=%s operator_id=%s",
        task_id,
        operator_id,
    )
    return task


def resolve_operator_task(
    *,
    task_id: int,
    operator_id: str,
    resolution: OperatorTaskResolution,
    comment: str | None,
    db_adapter: OperatorTaskDbAdapter,
) -> OperatorTask:
    existing_task = db_adapter.get_operator_task(task_id)
    if existing_task is None:
        raise OperatorTaskNotFoundError("Operator task not found")

    task = db_adapter.resolve_in_progress_task_and_update_warmup(
        task_id=task_id,
        operator_id=operator_id,
        resolution=resolution,
        comment=comment,
    )
    if task is None:
        raise OperatorTaskConflictError("Operator task is not in progress")
    logger.info(
        "operator_task_resolved task_id=%s operator_id=%s resolution=%s",
        task_id,
        operator_id,
        resolution,
    )
    return task
