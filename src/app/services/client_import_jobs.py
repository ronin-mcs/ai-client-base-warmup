import logging
import json

from sqlalchemy.exc import SQLAlchemyError

from app.database import SessionLocal
from app.db_adapters.clients import OfferClientDbAdapter
from app.db_adapters.jobs import JobDbAdapter
from app.models import JobStatus
from app.services.offer_clients import InvalidPhoneAtIndexError, OfferNotFoundError
from app.services.phone_security import PhoneValidationError, SecuredPhone, secure_phone


logger = logging.getLogger(__name__)


def build_client_csv_import_payload(*, phone_numbers: list[str], campaign_id: int) -> str:
    secured_phones = []

    for index, phone_number in enumerate(phone_numbers):
        try:
            secured_phone = secure_phone(phone_number)
        except PhoneValidationError as exc:
            raise InvalidPhoneAtIndexError(index) from exc

        secured_phones.append(
            {
                "encrypted": secured_phone.encrypted,
                "hash": secured_phone.hash,
                "region": secured_phone.region,
                "timezone": secured_phone.timezone,
            }
        )

    return json.dumps({"campaign_id": campaign_id, "secured_phones": secured_phones})


def process_client_csv_import_job(*, job_id: int) -> None:
    db = SessionLocal()
    jobs = JobDbAdapter(db)

    try:
        job = jobs.get_job(job_id)
        if job is None:
            logger.error("client_import_job_not_found job_id=%s", job_id)
            return

        if job.status == JobStatus.CANCELLED:
            logger.info("client_import_job_cancelled_before_start job_id=%s", job_id)
            return

        try:
            campaign_id, payload = _load_payload(job.payload_json)
        except (KeyError, TypeError, ValueError, json.JSONDecodeError):
            jobs.mark_failed(job, "Invalid CSV import job payload")
            logger.info("client_import_job_failed_invalid_payload job_id=%s", job_id)
            return

        offer_id = job.offer_id
        if offer_id is None:
            jobs.mark_failed(job, "CSV import job has no offer_id")
            logger.info("client_import_job_failed_missing_offer_id job_id=%s", job_id)
            return

        jobs.mark_running(job)
        logger.info(
            "client_import_job_started job_id=%s offer_id=%s campaign_id=%s total_count=%s",
            job_id,
            offer_id,
            campaign_id,
            len(payload),
        )

        for index, secured_phone in enumerate(payload):
            db.refresh(job)
            if job.status == JobStatus.CANCELLED:
                logger.info("client_import_job_cancelled job_id=%s processed_count=%s", job_id, job.processed_count)
                return

            try:
                _add_secured_client_to_offer(
                    offer_id=offer_id,
                    campaign_id=campaign_id,
                    secured_phone=secured_phone,
                    db_adapter=OfferClientDbAdapter(db),
                )
            except InvalidPhoneAtIndexError as exc:
                jobs.mark_failed(job, f"Invalid phone number at CSV row {index + 1}")
                logger.info("client_import_job_failed_invalid_phone job_id=%s row=%s", job_id, index + 1)
                return
            except OfferNotFoundError:
                jobs.mark_failed(job, "Offer not found")
                logger.info("client_import_job_failed_offer_not_found job_id=%s offer_id=%s", job_id, offer_id)
                return

            jobs.increment_processed(job)

        jobs.mark_completed(job)
        logger.info(
            "client_import_job_completed job_id=%s campaign_id=%s processed_count=%s",
            job_id,
            campaign_id,
            job.processed_count,
        )
    except SQLAlchemyError:
        db.rollback()
        job = jobs.get_job(job_id)
        if job is not None:
            jobs.mark_failed(job, "Database error while processing CSV import")
        logger.exception("client_import_job_database_error job_id=%s", job_id)
    finally:
        db.close()


def _load_payload(payload_json: str | None) -> tuple[int, list[SecuredPhone]]:
    if not payload_json:
        raise ValueError("CSV import job has no payload")

    payload = json.loads(payload_json)
    return (
        int(payload["campaign_id"]),
        [
            SecuredPhone(
                encrypted=item["encrypted"],
                hash=item["hash"],
                region=item.get("region"),
                timezone=item.get("timezone"),
            )
            for item in payload.get("secured_phones", [])
        ],
    )


def _add_secured_client_to_offer(
    *,
    offer_id: int,
    campaign_id: int,
    secured_phone: SecuredPhone,
    db_adapter: OfferClientDbAdapter,
) -> None:
    offer = db_adapter.get_offer(offer_id)
    if offer is None:
        raise OfferNotFoundError("Offer not found")

    client = db_adapter.get_client_by_phone_hash(secured_phone.hash)
    if client is None:
        client = db_adapter.create_client(
            phone_encrypted=secured_phone.encrypted,
            phone_hash=secured_phone.hash,
            phone_region=secured_phone.region,
            phone_timezone=secured_phone.timezone,
        )

    warmup = db_adapter.get_warmup(client_id=client.id, campaign_id=campaign_id)
    if warmup is None:
        db_adapter.create_warmup(
            client_id=client.id,
            offer_id=offer_id,
            campaign_id=campaign_id,
            agent_id=db_adapter.get_random_agent_id(),
            first_touch=db_adapter.get_first_touch(offer_id),
        )

    db_adapter.commit()
