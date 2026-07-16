import json
import os
from datetime import datetime
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from app.messengers.base import (
    MessengerError,
    MessengerPermanentError,
    MessengerTransientError,
    MessengerChannelRef,
    MessengerChannelStatus,
    MessengerQrCode,
    MessengerSendResult,
)


class OpenWaAdapterError(MessengerError):
    pass


class OpenWaConfigError(OpenWaAdapterError, MessengerPermanentError):
    pass


class OpenWaPermanentError(OpenWaAdapterError, MessengerPermanentError):
    pass


class OpenWaTransientError(OpenWaAdapterError, MessengerTransientError):
    pass


class OpenWaMessengerAdapter:
    def __init__(
        self,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        default_provider_channel_id: str | None = None,
        timeout_seconds: int = 30,
    ) -> None:
        self.base_url = (base_url or os.getenv("OPENWA_BASE_URL") or "http://localhost:2785/api").rstrip("/")
        self.api_key = api_key or os.getenv("OPENWA_API_KEY")
        self.default_provider_channel_id = (
            default_provider_channel_id
            or os.getenv("OPENWA_DEFAULT_SESSION_ID")
        )
        self.timeout_seconds = timeout_seconds

    def create_channel(self, *, name: str) -> MessengerChannelRef:
        response = self._request(
            method="POST",
            path="/sessions",
            body={"name": name},
        )
        return MessengerChannelRef(
            provider_channel_id=str(response["id"]),
            status=str(response["status"]),
        )

    def connect_channel(self, *, provider_channel_id: str) -> MessengerChannelStatus:
        response = self._request(
            method="POST",
            path=f"/sessions/{provider_channel_id}/start",
            body=None,
        )
        return self._status_from_response(response)

    def disconnect_channel(self, *, provider_channel_id: str) -> MessengerChannelStatus:
        response = self._request(
            method="POST",
            path=f"/sessions/{provider_channel_id}/stop",
            body=None,
        )
        return self._status_from_response(response)

    def get_channel_status(self, *, provider_channel_id: str) -> MessengerChannelStatus:
        response = self._request(
            method="GET",
            path=f"/sessions/{provider_channel_id}",
            body=None,
        )
        return self._status_from_response(response)

    def get_qr_code(self, *, provider_channel_id: str) -> MessengerQrCode:
        response = self._request(
            method="GET",
            path=f"/sessions/{provider_channel_id}/qr",
            body=None,
        )
        return MessengerQrCode(
            qr_code=str(response["qrCode"]),
            status=str(response["status"]),
        )

    def send_text(
        self,
        *,
        provider_channel_id: str | None,
        chat_id: str | None,
        text: str,
        idempotency_key: str,
    ) -> MessengerSendResult:
        actual_provider_channel_id = provider_channel_id or self.default_provider_channel_id
        if actual_provider_channel_id is None:
            raise OpenWaConfigError("OPENWA_DEFAULT_SESSION_ID is required to send messages")

        if chat_id is None:
            raise OpenWaPermanentError("chat_id is required to send messages through OpenWA")

        response = self._request(
            method="POST",
            path=f"/sessions/{actual_provider_channel_id}/messages/send-text",
            body={
                "chatId": chat_id,
                "text": text,
            },
        )
        timestamp = response.get("timestamp")
        sent_at = datetime.utcfromtimestamp(timestamp) if isinstance(timestamp, int | float) else None
        return MessengerSendResult(
            external_message_id=str(response["messageId"]),
            sent_at=sent_at,
        )

    def _request(self, *, method: str, path: str, body: dict[str, Any] | None) -> dict[str, Any]:
        if not self.api_key:
            raise OpenWaConfigError("OPENWA_API_KEY is required")

        data = None
        headers = {
            "X-API-Key": self.api_key,
        }
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"

        request = Request(
            url=f"{self.base_url}{path}",
            data=data,
            headers=headers,
            method=method,
        )

        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                raw_body = response.read().decode("utf-8")
        except HTTPError as exc:
            error_body = exc.read().decode("utf-8", errors="replace")
            error_class = (
                OpenWaTransientError
                if exc.code in {408, 409, 429} or exc.code >= 500
                else OpenWaPermanentError
            )
            raise error_class(
                f"OpenWA request failed: status={exc.code} body={error_body}"
            ) from exc
        except URLError as exc:
            raise OpenWaTransientError(f"OpenWA is unavailable: {exc.reason}") from exc

        if not raw_body:
            return {}
        return json.loads(raw_body)

    @staticmethod
    def _status_from_response(response: dict[str, Any]) -> MessengerChannelStatus:
        return MessengerChannelStatus(
            provider_channel_id=str(response["id"]),
            status=str(response["status"]),
            phone=response.get("phone"),
            display_name=response.get("pushName"),
            last_error=response.get("lastError"),
        )
