from dataclasses import dataclass
from uuid import uuid4


@dataclass(frozen=True)
class WhatsappSendResult:
    external_message_id: str


class WhatsappAdapter:
    def send_message(
        self,
        *,
        chat_id: str | None,
        text: str,
        idempotency_key: str,
    ) -> WhatsappSendResult:
        """Send message through WhatsApp provider.

        This is a stub. Real provider integration will be added later.
        """
        return WhatsappSendResult(
            external_message_id=f"stub_whatsapp_{uuid4().hex}",
        )
