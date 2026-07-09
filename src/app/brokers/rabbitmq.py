import json
import logging
import os
from collections.abc import Callable


logger = logging.getLogger(__name__)

DEFAULT_RABBITMQ_URL = "amqp://guest:guest@localhost:5672/%2F"
DEFAULT_JOBS_QUEUE = "jobs"


class RabbitMqError(RuntimeError):
    pass


def should_use_rabbitmq_for_jobs() -> bool:
    return os.getenv("JOBS_BROKER", "db").strip().lower() == "rabbitmq"


def get_rabbitmq_url() -> str:
    return os.getenv("RABBITMQ_URL", DEFAULT_RABBITMQ_URL)


def get_jobs_queue_name() -> str:
    return os.getenv("RABBITMQ_JOBS_QUEUE", DEFAULT_JOBS_QUEUE)


def publish_job_created(*, job_id: int) -> None:
    try:
        pika = _import_pika()
        connection = pika.BlockingConnection(pika.URLParameters(get_rabbitmq_url()))
        channel = connection.channel()
        queue_name = get_jobs_queue_name()

        channel.queue_declare(queue=queue_name, durable=True)
        channel.basic_publish(
            exchange="",
            routing_key=queue_name,
            body=json.dumps({"job_id": job_id}).encode("utf-8"),
            properties=pika.BasicProperties(
                content_type="application/json",
                delivery_mode=2,
            ),
        )
        connection.close()
        logger.info("rabbitmq_job_published job_id=%s queue=%s", job_id, queue_name)
    except Exception as exc:
        raise RabbitMqError("Could not publish job to RabbitMQ") from exc


def consume_jobs(
    *,
    on_job: Callable[[int], None],
    prefetch_count: int,
) -> None:
    try:
        pika = _import_pika()
        connection = pika.BlockingConnection(pika.URLParameters(get_rabbitmq_url()))
        channel = connection.channel()
        queue_name = get_jobs_queue_name()

        channel.queue_declare(queue=queue_name, durable=True)
        channel.basic_qos(prefetch_count=prefetch_count)

        def handle_message(channel, method, properties, body) -> None:
            try:
                job_id = _read_job_id(body)
            except (KeyError, TypeError, ValueError, json.JSONDecodeError):
                logger.exception("rabbitmq_invalid_job_message body=%r", body)
                channel.basic_ack(delivery_tag=method.delivery_tag)
                return

            try:
                on_job(job_id)
            except Exception:
                logger.exception("rabbitmq_job_processing_failed job_id=%s", job_id)
                channel.basic_nack(delivery_tag=method.delivery_tag, requeue=True)
                return

            channel.basic_ack(delivery_tag=method.delivery_tag)

        channel.basic_consume(queue=queue_name, on_message_callback=handle_message)
        logger.info(
            "rabbitmq_jobs_consumer_started queue=%s prefetch_count=%s",
            queue_name,
            prefetch_count,
        )
        channel.start_consuming()
    except KeyboardInterrupt:
        logger.info("rabbitmq_jobs_consumer_stopped")
    except Exception as exc:
        raise RabbitMqError("Could not consume jobs from RabbitMQ") from exc


def _read_job_id(body: bytes) -> int:
    payload = json.loads(body.decode("utf-8"))
    job_id = int(payload["job_id"])
    if job_id <= 0:
        raise ValueError("job_id must be greater than 0")
    return job_id


def _import_pika():
    try:
        import pika
    except ImportError as exc:
        raise RabbitMqError("pika is not installed") from exc

    return pika
