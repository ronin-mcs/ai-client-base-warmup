import os
import unittest
from unittest.mock import patch

from app.messengers.dummy_adapter import DummyMessengerAdapter
from app.messengers.factory import (
    MessengerAdapterConfigError,
    create_messenger_adapter,
)
from app.messengers.openwa_adapter import OpenWaMessengerAdapter


class MessengerAdapterFactoryTest(unittest.TestCase):
    def test_factory_uses_dummy_from_environment(self) -> None:
        with patch.dict(os.environ, {"MESSENGER_ADAPTER": "dummy"}):
            self.assertIsInstance(create_messenger_adapter(), DummyMessengerAdapter)

    def test_factory_defaults_to_openwa(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsInstance(create_messenger_adapter(), OpenWaMessengerAdapter)

    def test_factory_rejects_unknown_adapter(self) -> None:
        with self.assertRaisesRegex(MessengerAdapterConfigError, "Unsupported MESSENGER_ADAPTER"):
            create_messenger_adapter(adapter_name="unknown")


if __name__ == "__main__":
    unittest.main()
