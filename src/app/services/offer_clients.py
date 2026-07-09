import logging
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.exc import IntegrityError

from app.db_adapters.clients import OfferClientDbAdapter
from app.models import Campaign, CampaignStatus
from app.services.phone_security import PhoneValidationError, secure_phone


logger = logging.getLogger(__name__)


class OfferNotFoundError(ValueError):
    pass


class CampaignNotFoundError(ValueError):
    pass


class CampaignOfferMismatchError(ValueError):
    pass


class CampaignCannotAcceptClientsError(ValueError):
    def __init__(self, campaign_status: CampaignStatus) -> None:
        self.campaign_status = campaign_status
        super().__init__(f"Campaign cannot accept clients with status {campaign_status}")


class DuplicateCampaignBaseError(ValueError):
    def __init__(self, existing_campaign_id: int) -> None:
        self.existing_campaign_id = existing_campaign_id
        super().__init__(f"Same client base already exists in campaign {existing_campaign_id}")


class InvalidPhoneAtIndexError(ValueError):
    def __init__(self, index: int) -> None:
        self.index = index
        super().__init__(f"Invalid phone number at index {index}")


@dataclass(frozen=True)
class AddOfferClientsResult:
    offer_id: int
    campaign_id: int
    received_count: int
    unique_count: int
    created_clients: int
    existing_clients: int
    created_warmups: int
    existing_warmups: int


def add_clients_to_offer(
    *,
    offer_id: int,
    campaign_id: int | None,
    force_new_campaign: bool,
    phone_numbers: list[str],
    db_adapter: OfferClientDbAdapter,
) -> AddOfferClientsResult:
    secured_phones_by_hash = {}
    for index, raw_phone in enumerate(phone_numbers):
        try:
            secured_phone = secure_phone(raw_phone)
        except PhoneValidationError as exc:
            logger.info("phone_validation_failed offer_id=%s index=%s", offer_id, index)
            raise InvalidPhoneAtIndexError(index) from exc

        secured_phones_by_hash[secured_phone.hash] = secured_phone

    first_touch = db_adapter.get_first_touch(offer_id)
    agent_id = db_adapter.get_random_agent_id()
    campaign = get_or_create_client_import_campaign(
        offer_id=offer_id,
        campaign_id=campaign_id,
        phone_hashes=set(secured_phones_by_hash.keys()),
        force_new_campaign=force_new_campaign,
        db_adapter=db_adapter,
    )

    created_clients = 0
    existing_clients = 0
    created_warmups = 0
    existing_warmups = 0

    try:
        for secured_phone in secured_phones_by_hash.values():
            client = db_adapter.get_client_by_phone_hash(secured_phone.hash)
            if client is None:
                client = db_adapter.create_client(
                    phone_encrypted=secured_phone.encrypted,
                    phone_hash=secured_phone.hash,
                    phone_region=secured_phone.region,
                    phone_timezone=secured_phone.timezone,
                )
                created_clients += 1
            else:
                existing_clients += 1

            warmup = db_adapter.get_warmup(client_id=client.id, campaign_id=campaign.id)
            if warmup is None:
                db_adapter.create_warmup(
                    client_id=client.id,
                    offer_id=offer_id,
                    campaign_id=campaign.id,
                    agent_id=agent_id,
                    first_touch=first_touch,
                )
                created_warmups += 1
            else:
                existing_warmups += 1
                logger.info(
                    "warmup_already_exists offer_id=%s campaign_id=%s client_id=%s",
                    offer_id,
                    campaign.id,
                    client.id,
                )

        db_adapter.commit()
    except IntegrityError:
        db_adapter.rollback()
        logger.exception("add_clients_integrity_error offer_id=%s", offer_id)
        raise

    return AddOfferClientsResult(
        offer_id=offer_id,
        campaign_id=campaign.id,
        received_count=len(phone_numbers),
        unique_count=len(secured_phones_by_hash),
        created_clients=created_clients,
        existing_clients=existing_clients,
        created_warmups=created_warmups,
        existing_warmups=existing_warmups,
    )


def get_or_create_client_import_campaign(
    *,
    offer_id: int,
    campaign_id: int | None,
    phone_hashes: set[str] | None = None,
    force_new_campaign: bool = False,
    db_adapter: OfferClientDbAdapter,
) -> Campaign:
    offer = db_adapter.get_offer(offer_id)
    if offer is None:
        logger.info("add_clients_offer_not_found offer_id=%s", offer_id)
        raise OfferNotFoundError("Offer not found")

    if campaign_id is None:
        if phone_hashes and not force_new_campaign:
            existing_campaign_id = _find_campaign_with_same_phone_hashes(
                offer_id=offer_id,
                phone_hashes=phone_hashes,
                db_adapter=db_adapter,
            )
            if existing_campaign_id is not None:
                logger.info(
                    "client_import_duplicate_base_detected offer_id=%s existing_campaign_id=%s",
                    offer_id,
                    existing_campaign_id,
                )
                raise DuplicateCampaignBaseError(existing_campaign_id)

        campaign = db_adapter.create_campaign(
            offer_id=offer_id,
            name=f"Campaign for offer {offer_id} at {datetime.utcnow().isoformat(timespec='seconds')}",
        )
        logger.info("client_import_campaign_created offer_id=%s campaign_id=%s", offer_id, campaign.id)
        return campaign

    campaign = db_adapter.get_campaign(campaign_id)
    if campaign is None:
        logger.info("client_import_campaign_not_found offer_id=%s campaign_id=%s", offer_id, campaign_id)
        raise CampaignNotFoundError("Campaign not found")

    if campaign.offer_id != offer_id:
        logger.info(
            "client_import_campaign_offer_mismatch offer_id=%s campaign_id=%s campaign_offer_id=%s",
            offer_id,
            campaign_id,
            campaign.offer_id,
        )
        raise CampaignOfferMismatchError("Campaign belongs to another offer")

    allowed_statuses = {
        CampaignStatus.DRAFT,
        CampaignStatus.PAUSED,
        CampaignStatus.STOPPED,
    }
    if campaign.status not in allowed_statuses:
        logger.info(
            "client_import_campaign_status_rejected offer_id=%s campaign_id=%s campaign_status=%s",
            offer_id,
            campaign_id,
            campaign.status,
        )
        raise CampaignCannotAcceptClientsError(campaign.status)

    return campaign


def _find_campaign_with_same_phone_hashes(
    *,
    offer_id: int,
    phone_hashes: set[str],
    db_adapter: OfferClientDbAdapter,
) -> int | None:
    for campaign in db_adapter.list_campaigns_for_offer(offer_id):
        existing_phone_hashes = db_adapter.get_campaign_phone_hashes(campaign.id)
        if existing_phone_hashes and existing_phone_hashes == phone_hashes:
            return campaign.id

    return None
