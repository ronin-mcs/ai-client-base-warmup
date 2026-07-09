from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.sql import func

from app.models import Agent, Campaign, Client, Offer, Touch, Warmup


class OfferClientDbAdapter:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_offer(self, offer_id: int) -> Offer | None:
        return self.db.get(Offer, offer_id)

    def get_campaign(self, campaign_id: int) -> Campaign | None:
        return self.db.get(Campaign, campaign_id)

    def list_campaigns_for_offer(self, offer_id: int) -> list[Campaign]:
        return list(
            self.db.scalars(
                select(Campaign)
                .where(Campaign.offer_id == offer_id)
                .order_by(Campaign.id)
            )
        )

    def get_campaign_phone_hashes(self, campaign_id: int) -> set[str]:
        return set(
            self.db.scalars(
                select(Client.phone_hash)
                .join(Warmup, Warmup.client_id == Client.id)
                .where(Warmup.campaign_id == campaign_id)
            )
        )

    def create_campaign(self, *, offer_id: int, name: str) -> Campaign:
        campaign = Campaign(offer_id=offer_id, name=name)
        self.db.add(campaign)
        self.db.flush()
        return campaign

    def get_first_touch(self, offer_id: int) -> Touch | None:
        return self.db.scalar(
            select(Touch)
            .where(Touch.offer_id == offer_id)
            .order_by(Touch.order_number)
            .limit(1)
        )

    def get_random_agent_id(self) -> int | None:
        return self.db.scalar(select(Agent.id).order_by(func.random()).limit(1))

    def get_client_by_phone_hash(self, phone_hash: str) -> Client | None:
        return self.db.scalar(select(Client).where(Client.phone_hash == phone_hash))

    def create_client(
        self,
        *,
        phone_encrypted: str,
        phone_hash: str,
        phone_region: str | None,
        phone_timezone: str | None,
    ) -> Client:
        client = Client(
            phone_encrypted=phone_encrypted,
            phone_hash=phone_hash,
            phone_region=phone_region,
            phone_timezone=phone_timezone,
        )
        self.db.add(client)
        self.db.flush()
        return client

    def get_warmup(self, *, client_id: int, campaign_id: int) -> Warmup | None:
        return self.db.scalar(
            select(Warmup).where(
                Warmup.client_id == client_id,
                Warmup.campaign_id == campaign_id,
            )
        )

    def create_warmup(
        self,
        *,
        client_id: int,
        offer_id: int,
        campaign_id: int,
        agent_id: int | None,
        first_touch: Touch | None,
    ) -> Warmup:
        next_touch_at = None
        next_touch_order = 1
        next_touch_id = None

        if first_touch is not None:
            next_touch_order = first_touch.order_number
            next_touch_id = first_touch.id
            next_touch_at = datetime.utcnow() + timedelta(minutes=first_touch.delay_minutes)

        warmup = Warmup(
            client_id=client_id,
            offer_id=offer_id,
            campaign_id=campaign_id,
            agent_id=agent_id,
            next_touch_order=next_touch_order,
            next_touch_id=next_touch_id,
            next_touch_at=next_touch_at,
        )
        self.db.add(warmup)
        self.db.flush()
        return warmup

    def commit(self) -> None:
        self.db.commit()

    def rollback(self) -> None:
        self.db.rollback()
