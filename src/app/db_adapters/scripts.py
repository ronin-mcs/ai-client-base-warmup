from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import Offer, OfferScriptVersion


class OfferScriptDbAdapter:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_offer(self, offer_id: int) -> Offer | None:
        return self.db.get(Offer, offer_id)

    def get_current_script(self, offer_id: int) -> OfferScriptVersion | None:
        return self.db.scalar(
            select(OfferScriptVersion)
            .where(
                OfferScriptVersion.offer_id == offer_id,
                OfferScriptVersion.is_active.is_(True),
            )
            .order_by(OfferScriptVersion.version.desc())
            .limit(1)
        )

    def get_latest_version_number(self, offer_id: int) -> int:
        latest_version = self.db.scalar(
            select(OfferScriptVersion.version)
            .where(OfferScriptVersion.offer_id == offer_id)
            .order_by(OfferScriptVersion.version.desc())
            .limit(1)
        )
        return latest_version or 0

    def list_versions(self, offer_id: int) -> list[OfferScriptVersion]:
        return list(
            self.db.scalars(
                select(OfferScriptVersion)
                .where(OfferScriptVersion.offer_id == offer_id)
                .order_by(OfferScriptVersion.version.desc())
            )
        )

    def get_version(self, *, offer_id: int, version: int) -> OfferScriptVersion | None:
        return self.db.scalar(
            select(OfferScriptVersion).where(
                OfferScriptVersion.offer_id == offer_id,
                OfferScriptVersion.version == version,
            )
        )

    def create_active_version(self, *, offer: Offer, script: str) -> OfferScriptVersion:
        self.deactivate_versions(offer.id)

        script_version = OfferScriptVersion(
            offer_id=offer.id,
            version=self.get_latest_version_number(offer.id) + 1,
            script=script,
            is_active=True,
        )
        self.db.add(script_version)
        self.db.flush()

        offer.script = script
        offer.active_script_version_id = script_version.id

        self.db.commit()
        self.db.refresh(script_version)
        return script_version

    def activate_version(self, *, offer: Offer, script_version: OfferScriptVersion) -> OfferScriptVersion:
        self.deactivate_versions(offer.id)

        script_version.is_active = True
        offer.script = script_version.script
        offer.active_script_version_id = script_version.id

        self.db.commit()
        self.db.refresh(script_version)
        return script_version

    def deactivate_versions(self, offer_id: int) -> None:
        self.db.execute(
            update(OfferScriptVersion)
            .where(OfferScriptVersion.offer_id == offer_id)
            .values(is_active=False)
        )

    def rollback(self) -> None:
        self.db.rollback()
