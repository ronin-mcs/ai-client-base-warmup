from sqlalchemy.orm import Session

from app.models import Campaign


class CampaignControlDbAdapter:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_campaign(self, campaign_id: int) -> Campaign | None:
        return self.db.get(Campaign, campaign_id)

    def save_campaign(self, campaign: Campaign) -> Campaign:
        self.db.commit()
        self.db.refresh(campaign)
        return campaign

    def rollback(self) -> None:
        self.db.rollback()
