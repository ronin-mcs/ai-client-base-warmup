from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.sql import func

from app.models import Agent, Touch, Warmup


class WarmupDbAdapter:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_warmup(self, warmup_id: int) -> Warmup | None:
        return self.db.get(Warmup, warmup_id)

    def get_random_agent_id(self) -> int | None:
        return self.db.scalar(select(Agent.id).order_by(func.random()).limit(1))

    def get_touch_by_order(self, *, offer_id: int, order_number: int) -> Touch | None:
        return self.db.scalar(
            select(Touch)
            .where(
                Touch.offer_id == offer_id,
                Touch.order_number == order_number,
            )
            .limit(1)
        )

    def assign_agent(self, warmup: Warmup, agent_id: int) -> None:
        warmup.agent_id = agent_id

    def assign_next_touch(self, warmup: Warmup, touch: Touch) -> None:
        warmup.next_touch_id = touch.id
        warmup.next_touch_order = touch.order_number
        warmup.next_touch_at = datetime.utcnow() + timedelta(minutes=touch.delay_minutes)

    def commit(self) -> None:
        self.db.commit()

    def rollback(self) -> None:
        self.db.rollback()

