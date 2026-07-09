import os

from celery import Celery


DEFAULT_CELERY_BROKER_URL = "amqp://guest:guest@localhost:5672//"


def get_celery_broker_url() -> str:
    return os.getenv(
        "CELERY_BROKER_URL",
        os.getenv("RABBITMQ_URL", DEFAULT_CELERY_BROKER_URL),
    )


celery_app = Celery(
    "ai_client_base_warmup",
    broker=get_celery_broker_url(),
    include=[
        "app.tasks.warmups",
        "app.tasks.messages",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_default_queue="warmups",
)
