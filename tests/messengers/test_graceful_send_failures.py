import json
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.messengers.dummy_adapter import DummyMessengerAdapterError
from app.messengers.base import MessengerTransientError
from app.models import (
    OutboxMessageQueue,
    OutboxMessageStatus,
    OutboxMessageType,
    Warmup,
    WarmupBusinessStatus,
    WarmupProcessingStatus,
)
from app.tasks.messages import send_warmup_message


class MessengerTaskFailureHandlingTest(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.session_factory = sessionmaker(bind=self.engine)
        with self.session_factory() as db:
            db.add(
                Warmup(
                    id=1,
                    client_id=1,
                    offer_id=1,
                    campaign_id=1,
                    next_touch_order=1,
                    business_status=WarmupBusinessStatus.ACTIVE,
                    processing_status=WarmupProcessingStatus.PROCESSING,
                    processing_token="claim-token",
                    locked_until=datetime.utcnow() + timedelta(minutes=30),
                )
            )
            db.add(
                OutboxMessageQueue(
                    id=1,
                    type=OutboxMessageType.WHATSAPP_MESSAGE,
                    status=OutboxMessageStatus.SENDING,
                    payload_json=json.dumps(
                        {
                            "warmup_id": 1,
                            "text": "Hello",
                            "processing_token": "claim-token",
                        }
                    ),
                    attempts=1,
                )
            )
            db.commit()

    def tearDown(self) -> None:
        self.engine.dispose()

    def test_missing_chat_id_fails_outbox_and_releases_warmup(self) -> None:
        with (
            patch("app.tasks.messages.SessionLocal", self.session_factory),
            patch("app.tasks.messages.create_messenger_adapter", return_value=object()),
            patch(
                "app.tasks.messages.send_outbox_whatsapp_message_service",
                side_effect=DummyMessengerAdapterError("chat_id is required"),
            ),
        ):
            send_warmup_message.run(outbox_message_id=1)

        with self.session_factory() as db:
            outbox_message = db.get(OutboxMessageQueue, 1)
            warmup = db.get(Warmup, 1)
            self.assertEqual(outbox_message.status, OutboxMessageStatus.FAILED)
            self.assertEqual(outbox_message.last_error, "chat_id is required")
            self.assertEqual(warmup.business_status, WarmupBusinessStatus.FAILED)
            self.assertEqual(warmup.processing_status, WarmupProcessingStatus.IDLE)
            self.assertIsNone(warmup.processing_token)
            self.assertIsNone(warmup.locked_until)
            self.assertEqual(warmup.last_error, "chat_id is required")

    def test_transient_error_returns_outbox_to_pending(self) -> None:
        with (
            patch("app.tasks.messages.SessionLocal", self.session_factory),
            patch("app.tasks.messages.create_messenger_adapter", return_value=object()),
            patch(
                "app.tasks.messages.send_outbox_whatsapp_message_service",
                side_effect=MessengerTransientError("provider unavailable"),
            ),
        ):
            send_warmup_message.run(outbox_message_id=1)

        with self.session_factory() as db:
            outbox_message = db.get(OutboxMessageQueue, 1)
            warmup = db.get(Warmup, 1)
            self.assertEqual(outbox_message.status, OutboxMessageStatus.PENDING)
            self.assertEqual(outbox_message.last_error, "provider unavailable")
            self.assertEqual(warmup.business_status, WarmupBusinessStatus.ACTIVE)
            self.assertEqual(warmup.processing_status, WarmupProcessingStatus.PROCESSING)
            self.assertEqual(warmup.processing_token, "claim-token")


if __name__ == "__main__":
    unittest.main()
