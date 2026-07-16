from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


class MessengerError(Exception):
    """Base exception for messenger provider failures."""


class MessengerPermanentError(MessengerError):
    """Retrying cannot succeed without changing data or configuration."""


class MessengerTransientError(MessengerError):
    """Retrying may succeed without changing data or configuration."""


@dataclass(frozen=True)
class MessengerChannelRef:
    provider_channel_id: str
    status: str


@dataclass(frozen=True)
class MessengerChannelStatus:
    provider_channel_id: str
    status: str
    phone: str | None = None
    display_name: str | None = None
    last_error: str | None = None


@dataclass(frozen=True)
class MessengerQrCode:
    qr_code: str
    status: str


@dataclass(frozen=True)
class MessengerSendResult:
    external_message_id: str
    sent_at: datetime | None = None


class MessengerAdapter(Protocol):
    def create_channel(self, *, name: str) -> MessengerChannelRef:
        """Create a provider-side channel/session."""
        ...

    def connect_channel(self, *, provider_channel_id: str) -> MessengerChannelStatus:
        """Start/connect a provider-side channel/session."""
        ...

    def disconnect_channel(self, *, provider_channel_id: str) -> MessengerChannelStatus:
        """Stop/disconnect a provider-side channel/session."""
        ...

    def get_channel_status(self, *, provider_channel_id: str) -> MessengerChannelStatus:
        """Read provider-side channel/session status."""
        ...

    def get_qr_code(self, *, provider_channel_id: str) -> MessengerQrCode:
        """Read QR code if this provider uses QR authentication."""
        ...

    def send_text(
        self,
        *,
        provider_channel_id: str | None,
        chat_id: str | None,
        text: str,
        idempotency_key: str,
    ) -> MessengerSendResult:
        """Send a plain text message through the provider."""
        ...
