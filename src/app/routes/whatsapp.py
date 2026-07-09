from typing import Annotated

from fastapi import APIRouter, Header, Path, Query, Request

from app.routes.common import not_implemented


router = APIRouter(prefix="/webhooks/whatsapp", tags=["WhatsApp"])


@router.get("/{account_id}")
async def verify_webhook(
    account_id: Annotated[str, Path(min_length=1)],
    mode: Annotated[str | None, Query(alias="hub.mode")] = None,
    verify_token: Annotated[str | None, Query(alias="hub.verify_token")] = None,
    challenge: Annotated[str | None, Query(alias="hub.challenge")] = None,
) -> None:
    not_implemented()


@router.post("/{account_id}")
async def receive_webhook(
    account_id: Annotated[str, Path(min_length=1)],
    request: Request,
    signature: Annotated[str | None, Header(alias="X-Hub-Signature-256")] = None,
) -> None:
    not_implemented()
