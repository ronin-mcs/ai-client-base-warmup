import logging
from dataclasses import dataclass

from sqlalchemy.exc import IntegrityError

from app.db_adapters.scripts import OfferScriptDbAdapter
from app.models import OfferScriptVersion


logger = logging.getLogger(__name__)


class OfferForScriptNotFoundError(ValueError):
    pass


class ScriptVersionNotFoundError(ValueError):
    pass


class EmptyScriptError(ValueError):
    pass


@dataclass(frozen=True)
class OfferScriptRead:
    offer_id: int
    script: str | None
    active_version: int | None


@dataclass(frozen=True)
class OfferScriptVersionRead:
    id: int
    offer_id: int
    version: int
    script: str
    is_active: bool


def get_offer_script(*, offer_id: int, db_adapter: OfferScriptDbAdapter) -> OfferScriptRead:
    offer = db_adapter.get_offer(offer_id)
    if offer is None:
        raise OfferForScriptNotFoundError("Offer not found")

    active_version = db_adapter.get_current_script(offer_id)
    return OfferScriptRead(
        offer_id=offer_id,
        script=offer.script,
        active_version=active_version.version if active_version is not None else None,
    )


def update_offer_script(
    *,
    offer_id: int,
    script: str,
    db_adapter: OfferScriptDbAdapter,
) -> OfferScriptVersionRead:
    script = script.strip()
    if not script:
        raise EmptyScriptError("Script cannot be empty")

    offer = db_adapter.get_offer(offer_id)
    if offer is None:
        raise OfferForScriptNotFoundError("Offer not found")

    try:
        script_version = db_adapter.create_active_version(offer=offer, script=script)
    except IntegrityError:
        db_adapter.rollback()
        raise

    logger.info(
        "offer_script_version_created offer_id=%s version=%s script_version_id=%s",
        offer_id,
        script_version.version,
        script_version.id,
    )
    return _to_read(script_version)


def list_offer_script_versions(
    *,
    offer_id: int,
    db_adapter: OfferScriptDbAdapter,
) -> list[OfferScriptVersionRead]:
    offer = db_adapter.get_offer(offer_id)
    if offer is None:
        raise OfferForScriptNotFoundError("Offer not found")

    return [_to_read(version) for version in db_adapter.list_versions(offer_id)]


def get_offer_script_version(
    *,
    offer_id: int,
    version: int,
    db_adapter: OfferScriptDbAdapter,
) -> OfferScriptVersionRead:
    offer = db_adapter.get_offer(offer_id)
    if offer is None:
        raise OfferForScriptNotFoundError("Offer not found")

    script_version = db_adapter.get_version(offer_id=offer_id, version=version)
    if script_version is None:
        raise ScriptVersionNotFoundError("Script version not found")

    return _to_read(script_version)


def activate_offer_script_version(
    *,
    offer_id: int,
    version: int,
    db_adapter: OfferScriptDbAdapter,
) -> OfferScriptVersionRead:
    offer = db_adapter.get_offer(offer_id)
    if offer is None:
        raise OfferForScriptNotFoundError("Offer not found")

    script_version = db_adapter.get_version(offer_id=offer_id, version=version)
    if script_version is None:
        raise ScriptVersionNotFoundError("Script version not found")

    script_version = db_adapter.activate_version(offer=offer, script_version=script_version)
    logger.info(
        "offer_script_version_activated offer_id=%s version=%s script_version_id=%s",
        offer_id,
        script_version.version,
        script_version.id,
    )
    return _to_read(script_version)


def _to_read(script_version: OfferScriptVersion) -> OfferScriptVersionRead:
    return OfferScriptVersionRead(
        id=script_version.id,
        offer_id=script_version.offer_id,
        version=script_version.version,
        script=script_version.script,
        is_active=script_version.is_active,
    )
