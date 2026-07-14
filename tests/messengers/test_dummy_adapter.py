import unittest

from app.messengers.dummy_adapter import (
    DummyMessengerAdapter,
    DummyMessengerAdapterError,
)


class DummyMessengerAdapterTest(unittest.TestCase):
    def test_channel_lifecycle(self) -> None:
        adapter = DummyMessengerAdapter()

        channel = adapter.create_channel(name="Test channel")
        self.assertEqual(channel.status, "created")

        connected = adapter.connect_channel(provider_channel_id=channel.provider_channel_id)
        self.assertEqual(connected.status, "ready")
        self.assertEqual(connected.display_name, "Test channel")

        qr_code = adapter.get_qr_code(provider_channel_id=channel.provider_channel_id)
        self.assertEqual(qr_code.qr_code, f"dummy-qr:{channel.provider_channel_id}")

        disconnected = adapter.disconnect_channel(provider_channel_id=channel.provider_channel_id)
        self.assertEqual(disconnected.status, "disconnected")

    def test_send_text_is_idempotent(self) -> None:
        adapter = DummyMessengerAdapter()

        first = adapter.send_text(
            provider_channel_id=None,
            chat_id="77001234567@c.us",
            text="Hello",
            idempotency_key="outbox_message:42",
        )
        second = adapter.send_text(
            provider_channel_id=None,
            chat_id="77001234567@c.us",
            text="Hello",
            idempotency_key="outbox_message:42",
        )

        self.assertEqual(second, first)
        self.assertTrue(first.external_message_id.startswith("dummy-message-"))
        self.assertIsNotNone(first.sent_at)

    def test_send_text_rejects_missing_chat_id(self) -> None:
        adapter = DummyMessengerAdapter()

        with self.assertRaisesRegex(DummyMessengerAdapterError, "chat_id is required"):
            adapter.send_text(
                provider_channel_id=None,
                chat_id=None,
                text="Hello",
                idempotency_key="outbox_message:42",
            )


if __name__ == "__main__":
    unittest.main()
