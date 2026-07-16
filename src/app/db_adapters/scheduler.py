from datetime import datetime

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.models import Campaign, CampaignStatus, Warmup, WarmupBusinessStatus, WarmupProcessingStatus


class SchedulerDbAdapter:
    def __init__(self, db: Session) -> None:
        self.db = db

    def list_running_campaigns(self) -> list[Campaign]:
        return list(
            self.db.scalars(
                select(Campaign)
                .where(Campaign.status == CampaignStatus.RUNNING)
                .order_by(Campaign.id)
            )
        )

    def list_candidate_warmups(
        self,
        *,
        campaign_ids: list[int],
        now: datetime,
        limit: int,
    ) -> list[Warmup]:
        if not campaign_ids:
            return []

        return list(
            self.db.scalars(
                select(Warmup)
                .where(
                    Warmup.campaign_id.in_(campaign_ids),
                    Warmup.business_status == WarmupBusinessStatus.ACTIVE,
                    or_(
                        Warmup.processing_status == WarmupProcessingStatus.IDLE,
                        Warmup.locked_until < now,
                    ),
                    or_(
                        Warmup.agent_id.is_(None),
                        Warmup.next_touch_id.is_(None),
                        Warmup.next_touch_at.is_(None),
                        Warmup.next_touch_at <= now,
                    ),
                )
                .order_by(Warmup.next_touch_at, Warmup.id)
                .limit(limit)
            )
        )

    def claim_warmup_for_processing(
        self,
        *,
        warmup_id: int,
        now: datetime,
        locked_until: datetime,
        processing_token: str,
    ) -> bool:
        """Atomically reserve one ready warmup for Celery processing.

        This prevents two scheduler workers from enqueueing the same warmup.
        The method returns True only for the worker that successfully changed
        the warmup state to queued.
        """
        result = self.db.execute(
            update(Warmup)
            .where(
                Warmup.id == warmup_id,
                Warmup.business_status == WarmupBusinessStatus.ACTIVE,
                Warmup.agent_id.is_not(None),
                Warmup.next_touch_id.is_not(None),
                Warmup.next_touch_at.is_not(None),
                Warmup.next_touch_at <= now,
                Warmup.campaign_id.in_(
                    select(Campaign.id).where(Campaign.status == CampaignStatus.RUNNING)
                ),
                or_(
                    Warmup.processing_status == WarmupProcessingStatus.IDLE,
                    Warmup.locked_until < now,
                ),
            )
            .values(
                processing_status=WarmupProcessingStatus.QUEUED,
                processing_token=processing_token,
                locked_until=locked_until,
                processing_attempts=0,
                last_error=None,
                last_error_at=None,
                last_updated=now,
            )
        )
        self.db.commit()
        return result.rowcount == 1

    def release_warmup_claim(self, *, warmup_id: int, processing_token: str) -> None:
        self.db.execute(
            update(Warmup)
            .where(
                Warmup.id == warmup_id,
                Warmup.processing_token == processing_token,
            )
            .values(
                processing_status=WarmupProcessingStatus.IDLE,
                processing_token=None,
                locked_until=None,
                last_updated=datetime.utcnow(),
            )
        )
        self.db.commit()
