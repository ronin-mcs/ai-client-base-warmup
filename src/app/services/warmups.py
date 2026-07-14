import logging
from dataclasses import dataclass

from app.db_adapters.warmups import WarmupDbAdapter
from app.models import Warmup, WarmupBusinessStatus


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class WarmupPreparationResult:
    warmup_id: int
    is_ready: bool
    agent_assigned: bool
    touch_assigned: bool
    missing_agent: bool
    missing_touch: bool


def prepare_warmup_if_needed(
    *,
    warmup: Warmup,
    db_adapter: WarmupDbAdapter,
) -> WarmupPreparationResult:
    agent_assigned = False
    touch_assigned = False
    missing_agent = False
    missing_touch = False

    if warmup.business_status != WarmupBusinessStatus.ACTIVE:
        return WarmupPreparationResult(
            warmup_id=warmup.id,
            is_ready=False,
            agent_assigned=False,
            touch_assigned=False,
            missing_agent=False,
            missing_touch=False,
        )

    if warmup.agent_id is None:
        agent_id = db_adapter.get_random_agent_id()
        if agent_id is None:
            missing_agent = True
        else:
            db_adapter.assign_agent(warmup, agent_id)
            agent_assigned = True

    if warmup.next_touch_id is None or warmup.next_touch_at is None:
        touch = db_adapter.get_touch_by_order(
            offer_id=warmup.offer_id,
            order_number=warmup.next_touch_order,
        )
        if touch is None:
            missing_touch = True
        else:
            db_adapter.assign_next_touch(warmup, touch)
            touch_assigned = True

    if agent_assigned or touch_assigned:
        db_adapter.commit()
        logger.info(
            "warmup_prepared warmup_id=%s agent_assigned=%s touch_assigned=%s",
            warmup.id,
            agent_assigned,
            touch_assigned,
        )

    is_ready = (
        warmup.business_status == WarmupBusinessStatus.ACTIVE
        and warmup.agent_id is not None
        and warmup.next_touch_id is not None
        and warmup.next_touch_at is not None
    )

    if not is_ready:
        logger.info(
            "warmup_not_ready warmup_id=%s missing_agent=%s missing_touch=%s",
            warmup.id,
            missing_agent,
            missing_touch,
        )

    return WarmupPreparationResult(
        warmup_id=warmup.id,
        is_ready=is_ready,
        agent_assigned=agent_assigned,
        touch_assigned=touch_assigned,
        missing_agent=missing_agent,
        missing_touch=missing_touch,
    )
