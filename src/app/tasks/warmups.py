import logging
import random
from datetime import datetime, timedelta

from app.celery_app import celery_app
from app.database import SessionLocal
from app.db_adapters.llm import LlmDbAdapter
from app.db_adapters.warmup_processing import WarmupProcessingDbAdapter
from app.llm.factory import create_default_env_llm_adapter, create_llm_adapter_from_config
from app.llm.base import LlmPermanentError, LlmTransientError
from app.services.warmup_processing import process_warmup_touch_service


logger = logging.getLogger(__name__)
MAX_LLM_RETRIES = 3
LLM_RETRY_BASE_SECONDS = 5
LLM_RETRY_LOCK_MINUTES = 1


@celery_app.task(bind=True, name="warmups.process_touch", max_retries=MAX_LLM_RETRIES)
def process_warmup_touch(self, warmup_id: int, processing_token: str) -> None:
    logger.info("process_warmup_touch_started warmup_id=%s", warmup_id)
    db = SessionLocal()
    try:
        llm_config = LlmDbAdapter(db).get_default_model_config()
        if llm_config is None:
            llm_adapter = create_default_env_llm_adapter()
            logger.info("process_warmup_touch_llm_config_source source=env_fallback")
        else:
            llm_adapter = create_llm_adapter_from_config(llm_config)
            logger.info(
                "process_warmup_touch_llm_config_source source=db provider_id=%s model_id=%s model=%s",
                llm_config.provider.id,
                llm_config.model.id,
                llm_config.model.model,
            )

        process_warmup_touch_service(
            warmup_id=warmup_id,
            processing_token=processing_token,
            db_adapter=WarmupProcessingDbAdapter(db),
            llm_adapter=llm_adapter,
        )
    except LlmPermanentError as exc:
        db.rollback()
        error_message = _safe_error_message(exc)
        marked_failed = WarmupProcessingDbAdapter(db).mark_processing_failed(
            warmup_id=warmup_id,
            processing_token=processing_token,
            error_message=error_message,
        )
        logger.error(
            "process_warmup_touch_permanent_failure warmup_id=%s marked_failed=%s error=%s",
            warmup_id,
            marked_failed,
            error_message,
        )
        return
    except LlmTransientError as exc:
        db.rollback()
        error_message = _safe_error_message(exc)
        if self.request.retries >= MAX_LLM_RETRIES:
            marked_failed = WarmupProcessingDbAdapter(db).mark_processing_failed(
                warmup_id=warmup_id,
                processing_token=processing_token,
                error_message=f"LLM retries exhausted: {error_message}",
            )
            logger.error(
                "process_warmup_touch_retries_exhausted warmup_id=%s retries=%s marked_failed=%s error=%s",
                warmup_id,
                self.request.retries,
                marked_failed,
                error_message,
            )
            return

        retry_countdown = _retry_countdown(self.request.retries)
        marked_retry = WarmupProcessingDbAdapter(db).mark_processing_retry(
            warmup_id=warmup_id,
            processing_token=processing_token,
            error_message=error_message,
            locked_until=datetime.utcnow() + timedelta(minutes=LLM_RETRY_LOCK_MINUTES),
        )
        if not marked_retry:
            logger.info(
                "process_warmup_touch_retry_skipped warmup_id=%s reason=claim_not_owned",
                warmup_id,
            )
            return
        logger.warning(
            "process_warmup_touch_retry_scheduled warmup_id=%s retry=%s countdown_seconds=%s error=%s",
            warmup_id,
            self.request.retries + 1,
            retry_countdown,
            error_message,
        )
        raise self.retry(exc=exc, countdown=retry_countdown)
    except Exception:
        db.rollback()
        logger.exception("process_warmup_touch_failed warmup_id=%s", warmup_id)
        raise
    finally:
        db.close()


def _retry_countdown(retries: int) -> int:
    exponential_delay = LLM_RETRY_BASE_SECONDS * (2**retries)
    jitter = random.randint(0, LLM_RETRY_BASE_SECONDS)
    return min(exponential_delay + jitter, 60)


def _safe_error_message(exc: Exception) -> str:
    message = str(exc).strip() or exc.__class__.__name__
    return message[:2000]
