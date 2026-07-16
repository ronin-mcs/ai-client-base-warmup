# Workers

Здесь фиксируем worker-процессы проекта и их роли.

## Jobs Worker

Entrypoint:

```bash
python -m app.workers.jobs_worker
```

Разовый запуск для проверки:

```bash
python -m app.workers.jobs_worker --once
```

Режимы получения задач:

```text
db        worker сам периодически читает pending jobs из таблицы jobs
rabbitmq  worker слушает очередь RabbitMQ и получает job_id из сообщения
```

По умолчанию используется `db`.

Запуск через RabbitMQ:

```bash
JOBS_BROKER=rabbitmq python -m app.workers.jobs_worker --transport rabbitmq
```

PowerShell:

```powershell
$env:JOBS_BROKER = "rabbitmq"
python -m app.workers.jobs_worker --transport rabbitmq
```

Настройки RabbitMQ:

```text
JOBS_BROKER          db или rabbitmq
RABBITMQ_URL         amqp://guest:guest@localhost:5672/%2F
RABBITMQ_JOBS_QUEUE  jobs
```

Роль:

```text
Обрабатывает фоновые jobs из таблицы jobs.
```

Сейчас поддерживает:

```text
client_csv_import
```

Поток:

```text
1. Ищет jobs со status = pending.
2. Берёт job в обработку.
3. Меняет status на running.
4. Выполняет работу.
5. Периодически проверяет, не стал ли status = cancelled.
6. Завершает job со status completed / failed / cancelled.
```

Если включён RabbitMQ:

```text
1. API создаёт job в таблице jobs.
2. API публикует в RabbitMQ сообщение: { "job_id": 123 }.
3. Jobs Worker получает job_id из очереди.
4. Jobs Worker всё равно читает сам job из таблицы jobs.
5. Дальше обработка такая же, как в db-режиме.
```

Таблица `jobs` остаётся источником правды. RabbitMQ нужен только как способ быстро доставить worker-у сигнал “появилась новая job”.

Если RabbitMQ недоступен во время создания job, API логирует ошибку публикации, но сама job остаётся в БД со статусом `pending`. Её всё ещё можно обработать через db polling.

Важно:

```text
CSV import job не хранит открытые номера телефонов.
В payload лежат уже подготовленные secured records: phone_encrypted, phone_hash, phone_region, phone_timezone.
```

## Future workers

Пока не реализованы, но ожидаются позже:

```text
Scheduler Worker
  Готовит warmups через prepare_warmup_if_needed.
  Ищет ready warmups, у которых next_touch_at <= now, и ставит их в обработку.

AI Worker
  Берёт offer + touch + agent + history и генерирует текст сообщения через LLM.

Message Sender Worker
  Отправляет готовые сообщения через WhatsApp provider.

Incoming Message Worker
  Обрабатывает входящие сообщения из webhook: сохраняет messages, решает hold/AI/reply/complete.
```

## Celery / RabbitMQ

Для scheduler-потока RabbitMQ подключается через Celery.

Центральный файл настройки:

```text
src/app/celery_app.py
```

Переменные окружения:

```text
CELERY_BROKER_URL  amqp://guest:guest@localhost:5672//
RABBITMQ_URL       fallback, если CELERY_BROKER_URL не задан
```

Отдельный RabbitMQ adapter для scheduler-а не нужен: Celery сам берёт на себя publish/consume, ack, reconnect и работу с очередью.

В коде scheduler-а мы будем вызывать Celery task примерно так:

```python
process_warmup_touch.delay(warmup_id, processing_token)
```

А не писать напрямую в RabbitMQ.

Текущая task:

```text
src/app/tasks/warmups.py
warmups.process_touch
```

После генерации текста `warmups.process_touch` отправляет следующую задачу в отдельную очередь:

```text
queue: messages
task: messages.send_warmup_message
file: src/app/tasks/messages.py
```

Теперь между генерацией текста и Celery task стоит outbox table:

```text
warmups.process_touch
  → генерирует текст
  → создаёт outbox_message_queue(status=pending)

Outbox Worker
  → читает pending outbox messages
  → ставит status=sending
  → отправляет outbox_message_id в Celery queue=messages

messages.send_warmup_message
  → получает outbox_message_id
  → позже отправит сообщение через WhatsApp/message router
```

Outbox Worker:

```bash
python -m app.workers.outbox_worker
```

Разовый запуск:

```bash
python -m app.workers.outbox_worker --once
```

Эта task позже будет отвечать за отправку через WhatsApp/message router, сохранение outgoing message, перевод warmup на следующее касание и установку `outbox_message_queue.status = sent`.

Текущий WhatsApp-side flow:

```text
messages.send_warmup_message(outbox_message_id)
  → пытается вставить messages(direction=outgoing, idempotency_key=outbox_message:{id})
  → если unique conflict: завершается без ошибки, Celery ack
  → если вставка успешна: ставит outbox_message_queue.status = sent
  → flush
  → вызывает MessengerAdapter.send_text(...)
  → пишет provider external_message_id в messages.external_message_id
  → commit
  → task завершается успешно, Celery ack
```

## Message Sender / WhatsApp Delivery layer

Этот слой отвечает за доставку уже сгенерированного сообщения во внешний WhatsApp provider.

Физически это Celery task, а не отдельный polling-process:

```text
queue: messages
task: messages.send_warmup_message
file: src/app/tasks/messages.py
```

Основные файлы:

```text
src/app/tasks/messages.py
  Celery task. Получает outbox_message_id и открывает DB session.

src/app/services/whatsapp_messages.py
  Бизнес-логика отправки outbox-сообщения.

src/app/db_adapters/whatsapp_messages.py
  DB-запросы для outbox и messages.

src/app/messengers/base.py
  Общий интерфейс MessengerAdapter.

src/app/messengers/openwa_adapter.py
  OpenWA provider adapter для WhatsApp.
```

Таблицы:

```text
outbox_message_queue
  Хранит намерение отправить сообщение.

messages
  История входящих и исходящих сообщений.
  Для outgoing message поле idempotency_key хранит ключ вида outbox_message:{id}.
  Поле external_message_id хранит реальный id сообщения у WhatsApp/provider.
```

Идемпотентность:

```text
1. Celery может повторно доставить task.
2. Task сначала пытается создать outgoing message с idempotency_key = outbox_message:{id}.
3. idempotency_key unique.
4. Если conflict — значит такое исходящее сообщение уже создано.
5. В таком случае task завершается без ошибки, и Celery ack-ает сообщение.
```

Future improvement:

```text
Сейчас messages.idempotency_key строится из outbox_message.id:
outbox_message:{id}

Для MVP этого достаточно.

Но если в будущем мы будем регулярно чистить outbox_message_queue, лучше добавить отдельную колонку:
outbox_message_queue.idempotency_key

Например:
outbox_message:{uuid}

Тогда messages будет хранить именно этот стабильный ключ, а не ключ, завязанный на primary key id.
Это полностью уберёт зависимость от того, переиспользует ли конкретная БД старые id после очистки outbox.
```

Ack:

```text
Celery ack происходит автоматически после успешного завершения task.
Мы не вызываем ack вручную.
Если task бросает exception, Celery может retry-нуть задачу.
```

Слой обработки warmup touch:

```text
src/app/tasks/warmups.py
  Celery task. Открывает DB session и вызывает service.

src/app/tasks/messages.py
  Celery task для отправки сообщения по outbox_message_id.

src/app/services/warmup_processing.py
  Бизнес-логика обработки одного warmup.

src/app/db_adapters/warmup_processing.py
  DB-запросы для обработки warmup touch.

src/app/db_adapters/outbox_messages.py
  DB-запросы для outbox queue.

src/app/llm/openai_adapter.py
  Adapter для будущего вызова LLM.
```

Scheduler отправляет готовый warmup в Celery так:

```python
process_warmup_touch.delay(warmup.id, processing_token)
```

## Завершение warmup и campaign

После успешной подготовки outgoing message `messages.send_warmup_message` делает DB-часть до вызова WhatsApp:

```text
1. Создаёт messages(direction=outgoing, idempotency_key=outbox_message:{id})
2. Ставит outbox_message_queue.status = sent
3. Ищет следующее касание по offer_id + next_touch_order + 1
4. Если следующее касание есть:
   - обновляет warmup.next_touch_order
   - обновляет warmup.next_touch_id
   - ставит warmup.next_touch_at = now + delay_minutes
5. Если следующего касания нет:
   - ставит warmup.business_status = completed
   - очищает warmup.next_touch_id
   - очищает warmup.next_touch_at
6. Если после этого в campaign не осталось active warmups:
   - campaign.status = completed
   - создаётся notifications(type=campaign_completed, status=unread)
7. Делает flush
8. Вызывает MessengerAdapter.send_text(...)
9. Делает commit
10. Отдельным best-effort commit пытается записать provider external_message_id
```

Почему именно так: WhatsApp вызывается после DB flush, но до commit. Если DB-изменения не проходят, внешняя отправка не происходит. Если provider id не удалось сохранить после отправки, сообщение всё равно считается отправленным, а `external_message_id` может остаться пустым.

## Warmup readiness

Warmup считается готовым к отправке касания, если:

```text
business_status = active
agent_id is not null
next_touch_id is not null
next_touch_at is not null
processing_status = idle
```

Scheduler перед отправкой в Celery делает atomic claim:

```text
idle -> queued
processing_token = uuid
locked_until = now + 30 minutes
```

Celery task получает `warmup_id + processing_token` и переводит warmup:

```text
queued -> processing
```

Если второй scheduler или старый Celery task попробует обработать тот же warmup, token/status не совпадут, и задача будет пропущена. После успешной отправки сообщения WhatsApp layer освобождает warmup:

```text
processing -> idle
processing_token = null
locked_until = null
```

`locked_until` нужен как страховка: если worker умер, claim не останется вечным.

## Graceful обработка ошибок LLM

AI worker разделяет ошибки provider-а на два класса:

```text
permanent
  неверный/отозванный API key, неверный base URL, billing/quota,
  недоступная модель или другой 4xx, который не исправится повтором

transient
  network/timeout, обычный rate limit, HTTP 408/409 и 5xx
```

Для `permanent` ошибки warmup атомарно переводится в:

```text
business_status = failed
processing_status = idle
processing_token = null
locked_until = null
last_error = безопасное описание ошибки
last_error_at = now
```

Для `transient` ошибки сохраняются `last_error`/`last_error_at`, технический
статус возвращается в `queued`, а Celery выполняет до трёх retry с exponential
backoff и jitter. Retry-lock ставится на одну минуту. После исчерпания retry
warmup переводится в `failed` и lock освобождается.

Если клиент был добавлен до настройки agents или touch sequence, warmup может быть создан не полностью готовым:

```text
agent_id = null
next_touch_id = null
next_touch_at = null
```

Для этого есть lazy preparation:

```text
prepare_warmup_if_needed(warmup)
```

Функция:

```text
1. Если agent_id пустой — выбирает случайного agent.
2. Если next_touch_id/next_touch_at пустые — ищет touch по offer_id + next_touch_order.
3. Если данные появились — обновляет warmup.
4. Если agents/touches ещё нет — оставляет warmup not ready.
```

Эту функцию должен вызывать будущий Scheduler Worker или Message Worker перед обработкой warmup.
