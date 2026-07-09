import logging

from app.celery_app import celery_app
from app.database import SessionLocal
from app.db_adapters.warmup_processing import WarmupProcessingDbAdapter
from app.llm.openai_adapter import OpenAiLlmAdapter
from app.services.warmup_processing import process_warmup_touch_service


logger = logging.getLogger(__name__)


@celery_app.task(name="warmups.process_touch")
def process_warmup_touch(warmup_id: int, processing_token: str) -> None:
    logger.info("process_warmup_touch_started warmup_id=%s", warmup_id)
    db = SessionLocal()
    try:
        process_warmup_touch_service(
            warmup_id=warmup_id,
            processing_token=processing_token,
            db_adapter=WarmupProcessingDbAdapter(db),
            llm_adapter=OpenAiLlmAdapter(),
        )
    except Exception:
        db.rollback()
        logger.exception("process_warmup_touch_failed warmup_id=%s", warmup_id)
        raise
    finally:
        db.close()
