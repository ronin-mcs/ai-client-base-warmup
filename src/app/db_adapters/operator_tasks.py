from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import (
    OperatorTask,
    OperatorTaskResolution,
    OperatorTaskStatus,
    Warmup,
    WarmupBusinessStatus,
)


class OperatorTaskDbAdapter:
    def __init__(self, db: Session) -> None:
        self.db = db

    def list_operator_tasks(
        self,
        *,
        status: OperatorTaskStatus | None,
        assigned_to: str | None,
        limit: int,
    ) -> list[OperatorTask]:
        query = select(OperatorTask).order_by(OperatorTask.created_at.desc()).limit(limit)
        if status is not None:
            query = query.where(OperatorTask.status == status)
        if assigned_to is not None:
            query = query.where(OperatorTask.assigned_to == assigned_to)
        return list(self.db.scalars(query).all())

    def get_operator_task(self, task_id: int) -> OperatorTask | None:
        return self.db.get(OperatorTask, task_id)

    def assign_open_task(self, *, task_id: int, operator_id: str) -> bool:
        result = self.db.execute(
            update(OperatorTask)
            .where(
                OperatorTask.id == task_id,
                OperatorTask.status == OperatorTaskStatus.OPEN,
                OperatorTask.assigned_to.is_(None),
            )
            .values(
                status=OperatorTaskStatus.IN_PROGRESS,
                assigned_to=operator_id,
                updated_at=datetime.utcnow(),
            )
        )
        self.db.commit()
        return result.rowcount == 1

    def reassign_in_progress_task(self, *, task_id: int, operator_id: str) -> bool:
        result = self.db.execute(
            update(OperatorTask)
            .where(
                OperatorTask.id == task_id,
                OperatorTask.status == OperatorTaskStatus.IN_PROGRESS,
            )
            .values(
                assigned_to=operator_id,
                updated_at=datetime.utcnow(),
            )
        )
        self.db.commit()
        return result.rowcount == 1

    def resolve_in_progress_task_and_update_warmup(
        self,
        *,
        task_id: int,
        operator_id: str,
        resolution: OperatorTaskResolution,
        comment: str | None,
    ) -> OperatorTask | None:
        task = self.db.get(OperatorTask, task_id)
        if task is None or task.status != OperatorTaskStatus.IN_PROGRESS:
            return None

        warmup = self.db.get(Warmup, task.warmup_id)
        now = datetime.utcnow()

        result = self.db.execute(
            update(OperatorTask)
            .where(
                OperatorTask.id == task_id,
                OperatorTask.status == OperatorTaskStatus.IN_PROGRESS,
            )
            .values(
                status=OperatorTaskStatus.RESOLVED,
                resolved_by=operator_id,
                resolution=resolution,
                comment=comment,
                resolved_at=now,
                updated_at=now,
            )
        )

        if result.rowcount != 1:
            self.db.rollback()
            return None

        if warmup is not None:
            if resolution == OperatorTaskResolution.CONTINUE_WARMUP:
                warmup.business_status = WarmupBusinessStatus.ACTIVE
            elif resolution == OperatorTaskResolution.COMPLETE_WARMUP:
                warmup.business_status = WarmupBusinessStatus.COMPLETED
                warmup.next_touch_id = None
                warmup.next_touch_at = None
            elif resolution == OperatorTaskResolution.CANCEL_WARMUP:
                warmup.business_status = WarmupBusinessStatus.CANCELLED

            warmup.last_updated = now

        self.db.commit()
        self.db.refresh(task)
        return task
