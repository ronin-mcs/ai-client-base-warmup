import logging
from dataclasses import dataclass

from sqlalchemy.exc import IntegrityError

from app.db_adapters.touches import TouchDbAdapter
from app.models import Touch


logger = logging.getLogger(__name__)


class OfferNotFoundForTouchSequenceError(ValueError):
    pass


class DuplicateTouchOrderError(ValueError):
    pass


@dataclass(frozen=True)
class TouchSequenceItem:
    id: int
    order_number: int
    prompt: str
    delay_minutes: int


@dataclass(frozen=True)
class TouchSequence:
    offer_id: int
    steps: list[TouchSequenceItem]


def get_touch_sequence(*, offer_id: int, db_adapter: TouchDbAdapter) -> TouchSequence:
    offer = db_adapter.get_offer(offer_id)
    if offer is None:
        raise OfferNotFoundForTouchSequenceError("Offer not found")

    return TouchSequence(
        offer_id=offer_id,
        steps=[_to_item(touch) for touch in db_adapter.list_touches(offer_id)],
    )


def update_touch_sequence(
    *,
    offer_id: int,
    steps: list[dict],
    db_adapter: TouchDbAdapter,
) -> TouchSequence:
    offer = db_adapter.get_offer(offer_id)
    if offer is None:
        raise OfferNotFoundForTouchSequenceError("Offer not found")

    order_numbers = [step["order_number"] for step in steps]
    if len(order_numbers) != len(set(order_numbers)):
        raise DuplicateTouchOrderError("Duplicate touch order_number")

    try:
        touches = db_adapter.replace_touches(offer_id, steps)
    except IntegrityError:
        db_adapter.rollback()
        raise

    logger.info("touch_sequence_updated offer_id=%s steps_count=%s", offer_id, len(touches))
    return TouchSequence(
        offer_id=offer_id,
        steps=[_to_item(touch) for touch in touches],
    )


def _to_item(touch: Touch) -> TouchSequenceItem:
    return TouchSequenceItem(
        id=touch.id,
        order_number=touch.order_number,
        prompt=touch.prompt,
        delay_minutes=touch.delay_minutes,
    )
