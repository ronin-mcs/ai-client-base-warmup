import logging
from datetime import datetime

from app.db_adapters.campaign_controls import CampaignControlDbAdapter
from app.models import Campaign, CampaignStatus


logger = logging.getLogger(__name__)


class CampaignNotFoundError(Exception):
    pass


class CampaignStatusTransitionError(Exception):
    def __init__(
        self,
        *,
        current_status: CampaignStatus,
        target_status: CampaignStatus,
        allowed_from: set[CampaignStatus],
    ) -> None:
        self.current_status = current_status
        self.target_status = target_status
        self.allowed_from = allowed_from
        super().__init__(
            f"Cannot change campaign status from {current_status} to {target_status}"
        )


def start_campaign(
    *,
    campaign_id: int,
    db_adapter: CampaignControlDbAdapter,
) -> Campaign:
    return _change_status(
        campaign_id=campaign_id,
        target_status=CampaignStatus.RUNNING,
        allowed_from={
            CampaignStatus.DRAFT,
            CampaignStatus.PAUSED,
            CampaignStatus.STOPPED,
        },
        set_started_at=True,
        clear_stopped_at=True,
        db_adapter=db_adapter,
    )


def pause_campaign(
    *,
    campaign_id: int,
    db_adapter: CampaignControlDbAdapter,
) -> Campaign:
    return _change_status(
        campaign_id=campaign_id,
        target_status=CampaignStatus.PAUSED,
        allowed_from={CampaignStatus.RUNNING},
        db_adapter=db_adapter,
    )


def resume_campaign(
    *,
    campaign_id: int,
    db_adapter: CampaignControlDbAdapter,
) -> Campaign:
    return _change_status(
        campaign_id=campaign_id,
        target_status=CampaignStatus.RUNNING,
        allowed_from={
            CampaignStatus.PAUSED,
            CampaignStatus.STOPPED,
        },
        set_started_at=True,
        clear_stopped_at=True,
        db_adapter=db_adapter,
    )


def stop_campaign(
    *,
    campaign_id: int,
    db_adapter: CampaignControlDbAdapter,
) -> Campaign:
    return _change_status(
        campaign_id=campaign_id,
        target_status=CampaignStatus.STOPPED,
        allowed_from={
            CampaignStatus.DRAFT,
            CampaignStatus.RUNNING,
            CampaignStatus.PAUSED,
        },
        set_stopped_at=True,
        db_adapter=db_adapter,
    )


def _change_status(
    *,
    campaign_id: int,
    target_status: CampaignStatus,
    allowed_from: set[CampaignStatus],
    db_adapter: CampaignControlDbAdapter,
    set_started_at: bool = False,
    set_stopped_at: bool = False,
    clear_stopped_at: bool = False,
) -> Campaign:
    campaign = db_adapter.get_campaign(campaign_id)
    if campaign is None:
        raise CampaignNotFoundError("Campaign not found")

    current_status = campaign.status
    if current_status not in allowed_from:
        logger.info(
            "campaign_status_transition_rejected campaign_id=%s from_status=%s to_status=%s",
            campaign_id,
            current_status,
            target_status,
        )
        raise CampaignStatusTransitionError(
            current_status=current_status,
            target_status=target_status,
            allowed_from=allowed_from,
        )

    now = datetime.utcnow()
    campaign.status = target_status
    if set_started_at and campaign.started_at is None:
        campaign.started_at = now
    if set_stopped_at:
        campaign.stopped_at = now
    if clear_stopped_at:
        campaign.stopped_at = None

    saved_campaign = db_adapter.save_campaign(campaign)
    logger.info(
        "campaign_status_changed campaign_id=%s from_status=%s to_status=%s",
        campaign_id,
        current_status,
        target_status,
    )
    return saved_campaign
