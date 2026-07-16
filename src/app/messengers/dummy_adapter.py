import hashlib
from datetime import datetime, timezone
from threading import Lock
from uuid import uuid4

from app.messengers.base import (
    MessengerPermanentError,
    MessengerChannelRef,
    MessengerChannelStatus,
    MessengerQrCode,
    MessengerSendResult,
)


class DummyMessengerAdapterError(MessengerPermanentError):
    pass


class DummyMessengerAdapter:
    """In-memory messenger adapter for local development and tests.

    It never performs network I/O. Message ids are derived from the
    idempotency key, so retries receive the same provider-side id even when a
    new adapter instance is created.
    """

    def __init__(self, *, default_provider_channel_id: str = "dummy-default") -> None:
        self.default_provider_channel_id = default_provider_channel_id
        self._channels: dict[str, MessengerChannelStatus] = {
            default_provider_channel_id: MessengerChannelStatus(
                provider_channel_id=default_provider_channel_id,
                status="ready",
                phone="+10000000000",
                display_name="Dummy Messenger",
            )
        }
        self._sent_messages: dict[str, MessengerSendResult] = {}
        self._lock = Lock()

    def create_channel(self, *, name: str) -> MessengerChannelRef:
        provider_channel_id = f"dummy-{uuid4()}"
        self._channels[provider_channel_id] = MessengerChannelStatus(
            provider_channel_id=provider_channel_id,
            status="created",
            display_name=name,
        )
        return MessengerChannelRef(
            provider_channel_id=provider_channel_id,
            status="created",
        )

    def connect_channel(self, *, provider_channel_id: str) -> MessengerChannelStatus:
        return self._set_channel_status(provider_channel_id, "ready")

    def disconnect_channel(self, *, provider_channel_id: str) -> MessengerChannelStatus:
        return self._set_channel_status(provider_channel_id, "disconnected")

    def get_channel_status(self, *, provider_channel_id: str) -> MessengerChannelStatus:
        try:
            return self._channels[provider_channel_id]
        except KeyError as exc:
            raise DummyMessengerAdapterError(
                f"Dummy channel not found: {provider_channel_id}"
            ) from exc

    def get_qr_code(self, *, provider_channel_id: str) -> MessengerQrCode:
        status = self.get_channel_status(provider_channel_id=provider_channel_id)
        return MessengerQrCode(
            qr_code=f"dummy-qr:{provider_channel_id}",
            status=status.status,
        )

    def send_text(
        self,
        *,
        provider_channel_id: str | None,
        chat_id: str | None,
        text: str,
        idempotency_key: str,
    ) -> MessengerSendResult:
        actual_channel_id = provider_channel_id or self.default_provider_channel_id
        channel = self.get_channel_status(provider_channel_id=actual_channel_id)
        if channel.status != "ready":
            raise DummyMessengerAdapterError(
                f"Dummy channel is not ready: {actual_channel_id}"
            )
        if not chat_id:
            raise DummyMessengerAdapterError("chat_id is required")
        if not text:
            raise DummyMessengerAdapterError("text is required")
        if not idempotency_key:
            raise DummyMessengerAdapterError("idempotency_key is required")

        with self._lock:
            existing_result = self._sent_messages.get(idempotency_key)
            if existing_result is not None:
                return existing_result

            message_digest = hashlib.sha256(idempotency_key.encode("utf-8")).hexdigest()[:24]
            result = MessengerSendResult(
                external_message_id=f"dummy-message-{message_digest}",
                sent_at=datetime.now(timezone.utc),
            )
            self._sent_messages[idempotency_key] = result
            return result

    def _set_channel_status(
        self,
        provider_channel_id: str,
        status: str,
    ) -> MessengerChannelStatus:
        current = self.get_channel_status(provider_channel_id=provider_channel_id)
        updated = MessengerChannelStatus(
            provider_channel_id=current.provider_channel_id,
            status=status,
            phone=current.phone,
            display_name=current.display_name,
            last_error=current.last_error,
        )
        self._channels[provider_channel_id] = updated
        return updated
