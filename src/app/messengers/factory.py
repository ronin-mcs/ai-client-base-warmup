import os

from app.messengers.base import MessengerAdapter, MessengerPermanentError
from app.messengers.dummy_adapter import DummyMessengerAdapter
from app.messengers.openwa_adapter import OpenWaMessengerAdapter


class MessengerAdapterConfigError(MessengerPermanentError, ValueError):
    pass


def create_messenger_adapter(*, adapter_name: str | None = None) -> MessengerAdapter:
    selected_adapter = (adapter_name or os.getenv("MESSENGER_ADAPTER", "openwa")).strip().lower()

    if selected_adapter == "dummy":
        return DummyMessengerAdapter()
    if selected_adapter == "openwa":
        return OpenWaMessengerAdapter()

    raise MessengerAdapterConfigError(
        f"Unsupported MESSENGER_ADAPTER: {selected_adapter!r}. Expected 'dummy' or 'openwa'."
    )
