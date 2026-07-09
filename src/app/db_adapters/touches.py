from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import Offer, Touch


class TouchDbAdapter:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_offer(self, offer_id: int) -> Offer | None:
        return self.db.get(Offer, offer_id)

    def list_touches(self, offer_id: int) -> list[Touch]:
        return list(
            self.db.scalars(
                select(Touch)
                .where(Touch.offer_id == offer_id)
                .order_by(Touch.order_number)
            )
        )

    def replace_touches(self, offer_id: int, touch_items: list[dict]) -> list[Touch]:
        self.db.execute(delete(Touch).where(Touch.offer_id == offer_id))

        touches = [
            Touch(
                offer_id=offer_id,
                order_number=item["order_number"],
                prompt=item["prompt"],
                delay_minutes=item["delay_minutes"],
            )
            for item in touch_items
        ]
        self.db.add_all(touches)
        self.db.commit()

        return self.list_touches(offer_id)

    def rollback(self) -> None:
        self.db.rollback()

