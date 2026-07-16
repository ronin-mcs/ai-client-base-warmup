import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

import httpx
from celery.exceptions import Retry
from openai import AuthenticationError, RateLimitError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.database import Base
from app.db_adapters.warmup_processing import WarmupProcessingDbAdapter
from app.llm.base import LlmGenerateRequest, LlmPermanentError, LlmTransientError
from app.llm.openai_adapter import OpenAiLlmAdapter
from app.models import (
    Warmup,
    WarmupBusinessStatus,
    WarmupProcessingStatus,
)
from app.tasks.warmups import process_warmup_touch


class OpenAiFailureClassificationTest(unittest.TestCase):
    def test_invalid_base_url_is_permanent_configuration_error(self) -> None:
        with self.assertRaisesRegex(LlmPermanentError, "absolute http"):
            OpenAiLlmAdapter(
                api_key="test-key",
                base_url="api.openai.com/v1",
            )

    def test_authentication_error_is_permanent(self) -> None:
        error = _status_error(
            AuthenticationError,
            status_code=401,
            error_code="invalid_api_key",
        )
        adapter = OpenAiLlmAdapter(client=_FailingClient(error))

        with self.assertRaisesRegex(LlmPermanentError, "invalid_api_key"):
            adapter.decide(request=LlmGenerateRequest(prompt="test"))

    def test_rate_limit_is_transient(self) -> None:
        error = _status_error(
            RateLimitError,
            status_code=429,
            error_code="rate_limit_exceeded",
        )
        adapter = OpenAiLlmAdapter(client=_FailingClient(error))

        with self.assertRaises(LlmTransientError):
            adapter.decide(request=LlmGenerateRequest(prompt="test"))

    def test_insufficient_quota_is_permanent(self) -> None:
        error = _status_error(
            RateLimitError,
            status_code=429,
            error_code="insufficient_quota",
        )
        adapter = OpenAiLlmAdapter(client=_FailingClient(error))

        with self.assertRaisesRegex(LlmPermanentError, "insufficient_quota"):
            adapter.decide(request=LlmGenerateRequest(prompt="test"))


class _FailingResponses:
    def __init__(self, error: Exception) -> None:
        self.error = error

    def create(self, **_: object) -> None:
        raise self.error


class _FailingClient:
    def __init__(self, error: Exception) -> None:
        self.responses = _FailingResponses(error)


def _status_error(
    error_type: type[AuthenticationError] | type[RateLimitError],
    *,
    status_code: int,
    error_code: str,
) -> AuthenticationError | RateLimitError:
    request = httpx.Request("POST", "https://api.openai.com/v1/responses")
    response = httpx.Response(status_code, request=request)
    return error_type(
        "OpenAI request failed",
        response=response,
        body={
            "error": {
                "code": error_code,
                "type": error_code,
                "message": error_code,
            }
        },
    )


class WarmupFailureStateTest(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.warmup = Warmup(
            id=1,
            client_id=1,
            offer_id=1,
            campaign_id=1,
            next_touch_order=1,
            business_status=WarmupBusinessStatus.ACTIVE,
            processing_status=WarmupProcessingStatus.QUEUED,
            processing_token="claim-token",
            locked_until=datetime.utcnow() + timedelta(minutes=30),
        )
        self.db.add(self.warmup)
        self.db.commit()
        self.adapter = WarmupProcessingDbAdapter(self.db)

    def tearDown(self) -> None:
        self.db.close()
        self.engine.dispose()

    def test_transient_failure_returns_claim_to_queued_for_retry(self) -> None:
        self.assertTrue(
            self.adapter.start_processing(
                warmup_id=1,
                processing_token="claim-token",
                locked_until=datetime.utcnow() + timedelta(minutes=30),
            )
        )
        retry_lock = datetime.utcnow() + timedelta(minutes=30)

        self.assertTrue(
            self.adapter.mark_processing_retry(
                warmup_id=1,
                processing_token="claim-token",
                error_message="temporary connection error",
                locked_until=retry_lock,
            )
        )

        self.db.refresh(self.warmup)
        self.assertEqual(self.warmup.business_status, WarmupBusinessStatus.ACTIVE)
        self.assertEqual(self.warmup.processing_status, WarmupProcessingStatus.QUEUED)
        self.assertEqual(self.warmup.processing_token, "claim-token")
        self.assertEqual(self.warmup.processing_attempts, 1)
        self.assertEqual(self.warmup.last_error, "temporary connection error")
        self.assertIsNotNone(self.warmup.last_error_at)

        self.assertTrue(
            self.adapter.start_processing(
                warmup_id=1,
                processing_token="claim-token",
                locked_until=datetime.utcnow() + timedelta(minutes=30),
            )
        )
        self.db.refresh(self.warmup)
        self.assertEqual(self.warmup.processing_attempts, 2)

    def test_permanent_failure_stops_warmup_and_releases_claim(self) -> None:
        self.assertTrue(
            self.adapter.mark_processing_failed(
                warmup_id=1,
                processing_token="claim-token",
                error_message="invalid API key",
            )
        )

        self.db.refresh(self.warmup)
        self.assertEqual(self.warmup.business_status, WarmupBusinessStatus.FAILED)
        self.assertEqual(self.warmup.processing_status, WarmupProcessingStatus.IDLE)
        self.assertIsNone(self.warmup.processing_token)
        self.assertIsNone(self.warmup.locked_until)
        self.assertEqual(self.warmup.last_error, "invalid API key")
        self.assertIsNotNone(self.warmup.last_error_at)


class WarmupTaskFailureHandlingTest(unittest.TestCase):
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
                    processing_status=WarmupProcessingStatus.QUEUED,
                    processing_token="claim-token",
                    locked_until=datetime.utcnow() + timedelta(minutes=30),
                )
            )
            db.commit()

    def tearDown(self) -> None:
        self.engine.dispose()

    def test_task_handles_permanent_error_without_raising(self) -> None:
        with (
            patch("app.tasks.warmups.SessionLocal", self.session_factory),
            patch("app.tasks.warmups.create_default_env_llm_adapter", return_value=object()),
            patch(
                "app.tasks.warmups.process_warmup_touch_service",
                side_effect=LlmPermanentError("invalid API key"),
            ),
        ):
            process_warmup_touch.run(1, "claim-token")

        with self.session_factory() as db:
            warmup = db.get(Warmup, 1)
            self.assertEqual(warmup.business_status, WarmupBusinessStatus.FAILED)
            self.assertEqual(warmup.processing_status, WarmupProcessingStatus.IDLE)
            self.assertIsNone(warmup.processing_token)
            self.assertEqual(warmup.last_error, "invalid API key")

    def test_task_schedules_retry_for_transient_error(self) -> None:
        with (
            patch("app.tasks.warmups.SessionLocal", self.session_factory),
            patch("app.tasks.warmups.create_default_env_llm_adapter", return_value=object()),
            patch(
                "app.tasks.warmups.process_warmup_touch_service",
                side_effect=LlmTransientError("temporary network error"),
            ),
            patch("app.tasks.warmups._retry_countdown", return_value=5),
            patch.object(process_warmup_touch, "retry", side_effect=Retry()),
        ):
            with self.assertRaises(Retry):
                process_warmup_touch.run(1, "claim-token")

        with self.session_factory() as db:
            warmup = db.get(Warmup, 1)
            self.assertEqual(warmup.business_status, WarmupBusinessStatus.ACTIVE)
            self.assertEqual(warmup.processing_status, WarmupProcessingStatus.QUEUED)
            self.assertEqual(warmup.processing_token, "claim-token")
            self.assertEqual(warmup.last_error, "temporary network error")


if __name__ == "__main__":
    unittest.main()
