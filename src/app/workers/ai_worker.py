"""AI worker.

This file documents the AI worker role.

The actual worker process is a Celery worker that listens to the `warmups`
queue and executes tasks from `app.tasks.warmups`.

Run from PowerShell:

    $env:PYTHONPATH = "src"
    $env:CELERY_BROKER_URL = "amqp://guest:guest@localhost:5672//"
    celery -A app.celery_app.celery_app worker --loglevel=info -Q warmups

Planned responsibility:

1. Receive warmup_id from Celery/RabbitMQ.
2. Load warmup context from DB.
3. Build LLM prompt from offer script, touch prompt, agent settings and message history.
4. Generate outgoing message.
5. Send message through WhatsApp/message router.
6. Save outgoing message and advance warmup state.
"""
