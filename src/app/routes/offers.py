import json
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.brokers.rabbitmq import RabbitMqError, publish_job_created, should_use_rabbitmq_for_jobs
from app.db_adapters.clients import OfferClientDbAdapter
from app.db_adapters.jobs import JobDbAdapter
from app.db_adapters.scripts import OfferScriptDbAdapter
from app.db_adapters.touches import TouchDbAdapter
from app.database import get_db
from app.models import Offer, Warmup
from app.routes.common import not_implemented
from app.services.client_import import (
    ClientImportError,
    is_multipart_request,
    read_campaign_id_from_request,
    read_force_new_campaign_from_request,
    read_phone_numbers_from_request,
)
from app.services.client_import_jobs import build_client_csv_import_payload
from app.services.offer_clients import (
    AddOfferClientsResult,
    CampaignCannotAcceptClientsError,
    CampaignNotFoundError,
    CampaignOfferMismatchError,
    DuplicateCampaignBaseError,
    InvalidPhoneAtIndexError,
    OfferNotFoundError,
    add_clients_to_offer,
    get_or_create_client_import_campaign,
)
from app.services.offer_scripts import (
    EmptyScriptError,
    OfferForScriptNotFoundError,
    OfferScriptRead as OfferScriptServiceRead,
    OfferScriptVersionRead as OfferScriptVersionServiceRead,
    ScriptVersionNotFoundError,
    activate_offer_script_version as activate_offer_script_version_service,
    get_offer_script as get_offer_script_service,
    get_offer_script_version as get_offer_script_version_service,
    list_offer_script_versions as list_offer_script_versions_service,
    update_offer_script as update_offer_script_service,
)
from app.services.touch_sequence import (
    DuplicateTouchOrderError,
    OfferNotFoundForTouchSequenceError,
    TouchSequence,
    get_touch_sequence as get_touch_sequence_service,
    update_touch_sequence as update_touch_sequence_service,
)


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/offers", tags=["Offers"])
DbSession = Annotated[Session, Depends(get_db)]


class OfferUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = None


class OfferRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    category_id: int
    name: str
    description: str | None
    script: str | None


class ClientListAdd(BaseModel):
    phone_numbers: list[str] = Field(min_length=1)


class ClientListAddResult(BaseModel):
    offer_id: int
    campaign_id: int
    received_count: int
    unique_count: int
    created_clients: int
    existing_clients: int
    created_warmups: int
    existing_warmups: int


class ClientCsvImportJobRead(BaseModel):
    job_id: int
    status: str
    offer_id: int
    campaign_id: int
    total_count: int
    processed_count: int


class OfferScriptUpdate(BaseModel):
    script: str = Field(min_length=1)


class OfferScriptRead(BaseModel):
    offer_id: int
    script: str | None
    active_version: int | None


class OfferScriptVersionRead(BaseModel):
    id: int
    offer_id: int
    version: int
    script: str
    is_active: bool


class TouchStep(BaseModel):
    order_number: int = Field(ge=1, le=15)
    prompt: str = Field(min_length=1)
    delay_minutes: int = Field(ge=0)


class TouchSequenceUpdate(BaseModel):
    steps: list[TouchStep] = Field(min_length=1, max_length=15)


class TouchStepRead(BaseModel):
    id: int
    order_number: int
    prompt: str
    delay_minutes: int


class TouchSequenceRead(BaseModel):
    offer_id: int
    steps: list[TouchStepRead]


@router.delete("/{offer_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_offer(
    offer_id: Annotated[int, Path(gt=0)],
    db: DbSession,
) -> None:
    offer = db.get(Offer, offer_id)
    if offer is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Offer not found",
        )

    warmup_exists = db.scalar(select(Warmup.id).where(Warmup.offer_id == offer_id).limit(1))
    if warmup_exists is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete offer while it has active warmups",
        )

    db.delete(offer)
    db.commit()
    logger.info("offer_deleted offer_id=%s", offer_id)


@router.patch("/{offer_id}", response_model=OfferRead)
async def update_offer(
    offer_id: Annotated[int, Path(gt=0)],
    payload: OfferUpdate,
    db: DbSession,
) -> Offer:
    offer = db.get(Offer, offer_id)
    if offer is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Offer not found",
        )

    update_data = payload.model_dump(exclude_unset=True)
    if not update_data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No fields to update",
        )

    if "name" in update_data and update_data["name"] is not None:
        name = update_data["name"].strip()
        if not name:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Offer name cannot be empty",
            )
        offer.name = name

    if "description" in update_data:
        offer.description = update_data["description"]

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Offer with this name already exists in this category",
        ) from exc

    db.refresh(offer)
    logger.info("offer_updated offer_id=%s fields=%s", offer_id, sorted(update_data.keys()))
    return offer


@router.post(
    "/{offer_id}/clients",
    response_model=ClientListAddResult | ClientCsvImportJobRead,
    status_code=status.HTTP_201_CREATED,
    responses={status.HTTP_202_ACCEPTED: {"description": "CSV import job accepted"}},
    openapi_extra={
        "requestBody": {
            "content": {
                "application/json": {
                    "schema": {
                        "type": "object",
                        "properties": {
                            "phone_numbers": {
                                "type": "array",
                                "items": {"type": "string"},
                            },
                            "campaign_id": {
                                "type": "integer",
                                "nullable": True,
                            },
                            "force_new_campaign": {
                                "type": "boolean",
                                "default": False,
                            }
                        },
                        "required": ["phone_numbers"],
                    }
                },
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "properties": {
                            "file": {
                                "type": "string",
                                "format": "binary",
                            },
                            "campaign_id": {
                                "type": "integer",
                                "nullable": True,
                            },
                            "force_new_campaign": {
                                "type": "boolean",
                                "default": False,
                            }
                        },
                        "required": ["file"],
                    }
                },
            },
            "required": True,
        }
    },
)
async def add_offer_clients(
    offer_id: Annotated[int, Path(gt=0)],
    request: Request,
    response: Response,
    db: DbSession,
) -> AddOfferClientsResult | ClientCsvImportJobRead:
    try:
        phone_numbers = await read_phone_numbers_from_request(request)
        campaign_id = await read_campaign_id_from_request(request)
        force_new_campaign = await read_force_new_campaign_from_request(request)

        if is_multipart_request(request):
            offer = db.get(Offer, offer_id)
            if offer is None:
                raise OfferNotFoundError("Offer not found")

            # Validate and secure phones before creating campaign.
            validation_payload_json = build_client_csv_import_payload(
                phone_numbers=phone_numbers,
                campaign_id=0,
            )
            validation_payload = json.loads(validation_payload_json)
            phone_hashes = {
                secured_phone["hash"]
                for secured_phone in validation_payload.get("secured_phones", [])
            }
            db_adapter = OfferClientDbAdapter(db)
            campaign = get_or_create_client_import_campaign(
                offer_id=offer_id,
                campaign_id=campaign_id,
                phone_hashes=phone_hashes,
                force_new_campaign=force_new_campaign,
                db_adapter=db_adapter,
            )
            db_adapter.commit()

            job = JobDbAdapter(db).create_client_csv_import_job(
                offer_id=offer_id,
                total_count=len(phone_numbers),
                payload_json=build_client_csv_import_payload(
                    phone_numbers=phone_numbers,
                    campaign_id=campaign.id,
                ),
            )
            response.status_code = status.HTTP_202_ACCEPTED
            logger.info(
                "client_csv_import_job_created job_id=%s offer_id=%s campaign_id=%s total_count=%s",
                job.id,
                offer_id,
                campaign.id,
                len(phone_numbers),
            )
            if should_use_rabbitmq_for_jobs():
                try:
                    publish_job_created(job_id=job.id)
                except RabbitMqError:
                    logger.exception(
                        "client_csv_import_job_publish_failed job_id=%s broker=rabbitmq",
                        job.id,
                    )
            return ClientCsvImportJobRead(
                job_id=job.id,
                status=job.status,
                offer_id=offer_id,
                campaign_id=campaign.id,
                total_count=job.total_count,
                processed_count=job.processed_count,
            )

        result = add_clients_to_offer(
            offer_id=offer_id,
            campaign_id=campaign_id,
            force_new_campaign=force_new_campaign,
            phone_numbers=phone_numbers,
            db_adapter=OfferClientDbAdapter(db),
        )
        logger.info(
            "offer_clients_added offer_id=%s campaign_id=%s received_count=%s unique_count=%s created_clients=%s existing_clients=%s created_warmups=%s existing_warmups=%s",
            result.offer_id,
            result.campaign_id,
            result.received_count,
            result.unique_count,
            result.created_clients,
            result.existing_clients,
            result.created_warmups,
            result.existing_warmups,
        )
        return result
    except OfferNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Offer not found",
        ) from exc
    except CampaignNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Campaign not found",
        ) from exc
    except CampaignOfferMismatchError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Campaign belongs to another offer",
        ) from exc
    except CampaignCannotAcceptClientsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Cannot add clients to campaign with status '{exc.campaign_status}'. "
                "Allowed statuses: draft, paused, stopped"
            ),
        ) from exc
    except DuplicateCampaignBaseError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "Same client base already exists for this offer",
                "existing_campaign_id": exc.existing_campaign_id,
                "hint": "Pass force_new_campaign=true to create a new campaign anyway",
            },
        ) from exc
    except InvalidPhoneAtIndexError as exc:
        logger.info("invalid_phone_rejected offer_id=%s index=%s", offer_id, exc.index)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid phone number at index {exc.index}",
        ) from exc
    except ClientImportError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Client or warmup already exists",
        ) from exc


@router.get("/{offer_id}/script", response_model=OfferScriptRead)
async def get_offer_script(
    offer_id: Annotated[int, Path(gt=0)],
    db: DbSession,
) -> OfferScriptServiceRead:
    try:
        return get_offer_script_service(
            offer_id=offer_id,
            db_adapter=OfferScriptDbAdapter(db),
        )
    except OfferForScriptNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Offer not found",
        ) from exc


@router.put("/{offer_id}/script", response_model=OfferScriptVersionRead)
async def update_offer_script(
    offer_id: Annotated[int, Path(gt=0)],
    payload: OfferScriptUpdate,
    db: DbSession,
) -> OfferScriptVersionServiceRead:
    try:
        return update_offer_script_service(
            offer_id=offer_id,
            script=payload.script,
            db_adapter=OfferScriptDbAdapter(db),
        )
    except EmptyScriptError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Script cannot be empty",
        ) from exc
    except OfferForScriptNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Offer not found",
        ) from exc
    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Script version could not be created",
        ) from exc


@router.get("/{offer_id}/script/versions", response_model=list[OfferScriptVersionRead])
async def list_script_versions(
    offer_id: Annotated[int, Path(gt=0)],
    db: DbSession,
) -> list[OfferScriptVersionServiceRead]:
    try:
        return list_offer_script_versions_service(
            offer_id=offer_id,
            db_adapter=OfferScriptDbAdapter(db),
        )
    except OfferForScriptNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Offer not found",
        ) from exc


@router.get("/{offer_id}/script/versions/{version}", response_model=OfferScriptVersionRead)
async def get_script_version(
    offer_id: Annotated[int, Path(gt=0)],
    version: Annotated[int, Path(ge=1)],
    db: DbSession,
) -> OfferScriptVersionServiceRead:
    try:
        return get_offer_script_version_service(
            offer_id=offer_id,
            version=version,
            db_adapter=OfferScriptDbAdapter(db),
        )
    except OfferForScriptNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Offer not found",
        ) from exc
    except ScriptVersionNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Script version not found",
        ) from exc


@router.post("/{offer_id}/script/versions/{version}/activate", response_model=OfferScriptVersionRead)
async def activate_script_version(
    offer_id: Annotated[int, Path(gt=0)],
    version: Annotated[int, Path(ge=1)],
    db: DbSession,
) -> OfferScriptVersionServiceRead:
    try:
        return activate_offer_script_version_service(
            offer_id=offer_id,
            version=version,
            db_adapter=OfferScriptDbAdapter(db),
        )
    except OfferForScriptNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Offer not found",
        ) from exc
    except ScriptVersionNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Script version not found",
        ) from exc


@router.get("/{offer_id}/touch-sequence", response_model=TouchSequenceRead)
async def get_touch_sequence(
    offer_id: Annotated[int, Path(gt=0)],
    db: DbSession,
) -> TouchSequence:
    try:
        return get_touch_sequence_service(
            offer_id=offer_id,
            db_adapter=TouchDbAdapter(db),
        )
    except OfferNotFoundForTouchSequenceError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Offer not found",
        ) from exc


@router.put("/{offer_id}/touch-sequence", response_model=TouchSequenceRead)
async def update_touch_sequence(
    offer_id: Annotated[int, Path(gt=0)],
    payload: TouchSequenceUpdate,
    db: DbSession,
) -> TouchSequence:
    try:
        return update_touch_sequence_service(
            offer_id=offer_id,
            steps=[step.model_dump() for step in payload.steps],
            db_adapter=TouchDbAdapter(db),
        )
    except OfferNotFoundForTouchSequenceError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Offer not found",
        ) from exc
    except DuplicateTouchOrderError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Touch order_number values must be unique",
        ) from exc
    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Touch sequence could not be updated",
        ) from exc
