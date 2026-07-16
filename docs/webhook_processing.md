# Webhook processing

Этот файл фиксирует будущую логику обработки входящих сообщений из мессенджеров.

Первая реализация ожидается для WhatsApp через OpenWA, но поток лучше проектировать как общий messenger webhook flow.

## Главное правило

Webhook endpoint должен быть быстрым.

Он не должен ждать LLM.

Правильный поток:

```text
messenger webhook
-> verify signature
-> save incoming message
-> find related warmup
-> claim warmup
-> enqueue incoming message task
-> return 200 OK
```

Почему:

```text
LLM может отвечать долго.
Внешний provider может повторить webhook, если мы долго не отдаём 200 OK.
Retry лучше контролировать внутри нашей очереди, а не через внешний webhook retry.
Webhook handler должен только принять событие и быстро сохранить его.
```

## Как найти warmup

Webhook от OpenWA примерно содержит:

```text
provider_channel_id / sessionId
chat_id
message text
external_message_id
timestamp
```

План поиска:

```text
1. Найти messenger_channel по provider_channel_id.
2. Найти client по chat_id.
3. Найти active warmup для client:
   - warmup.business_status = active
   - campaign.status = running
4. Если active warmup несколько — выбрать самый свежий по warmup.last_updated.
```

Позже можно усилить модель и хранить `messenger_channel_id` в messages/warmups/campaigns, чтобы точнее связывать входящие сообщения с каналом.

## Что делать при входящем сообщении

Если найден active/running warmup:

```text
1. Сохранить incoming message в messages.
2. Сдвинуть warmup.next_touch_at вперёд.
3. Забрать warmup через claim/processing_token.
4. Отправить Celery task на обработку входящего сообщения.
```

Зачем сдвигать `next_touch_at`:

```text
Если клиент только что ответил, нельзя сразу отправлять очередное scheduled touch.
Иначе получится странный диалог: клиент ответил, а бот тут же отправил заранее запланированное касание.
```

MVP cooldown:

```text
INBOUND_REPLY_COOLDOWN_MINUTES = 15
warmup.next_touch_at = now + 15 minutes
```

Позже cooldown можно вынести в настройки offer/campaign/agent.

## Anti-race логика

Incoming flow должен использовать тот же принцип, что scheduler:

```text
idle -> queued
processing_token = uuid
locked_until = now + N minutes
```

Это нужно, чтобы scheduler worker параллельно не взял тот же warmup и не отправил scheduled touch, пока мы отвечаем на входящее сообщение клиента.

Если claim не удалось создать:

```text
значит warmup уже обрабатывается другим worker-ом
incoming message всё равно сохранён
повторную обработку можно пропустить или поставить отдельный retry/event позже
```

## Incoming worker

Плановая Celery task:

```text
task: incoming.process_message
queue: incoming
```

Поток:

```text
incoming.process_message(warmup_id, message_id, processing_token)
-> проверить processing_token
-> загрузить warmup
-> загрузить историю сообщений
-> собрать prompt с trigger = incoming_message
-> вызвать LLM adapter
-> получить LlmDecision
```

Дальше используется тот же смысл `LlmDecision`, что и для scheduled touch.

## LlmDecision для incoming message

### send_message

```text
Создать outbox_message_queue(status = pending).
Message Sender позже отправит ответ через messenger adapter.
```

### handoff_to_operator

```text
Создать operator_task.
Поставить warmup.business_status = needs_operator.
Освободить processing lock.
```

### complete_warmup

```text
Поставить warmup.business_status = completed.
Очистить next_touch_id / next_touch_at.
Освободить processing lock.
```

### skip

```text
Не отправлять сообщение.
Оставить warmup.business_status = active.
Оставить next_touch_at с уже применённым inbound cooldown.
Освободить processing lock.
```

## Отличие от scheduler flow

Scheduler worker:

```text
Причина обработки: пришло время очередного касания.
trigger = scheduled_touch
```

Incoming worker:

```text
Причина обработки: клиент прислал входящее сообщение.
trigger = incoming_message
```

Оба flow могут переиспользовать общий LLM decision pipeline, но prompt должен учитывать trigger.

Для scheduled touch prompt говорит:

```text
Сгенерируй следующее касание или выбери другое действие.
```

Для incoming message prompt говорит:

```text
Клиент только что ответил. Реши: ответить, передать оператору, завершить или пропустить.
```

## Почему это не Jobs Worker

Входящее сообщение — это event, а не long-running admin job.

Jobs Worker нужен для операций вида:

```text
CSV import
bulk export
mass backfill
stats rebuild
```

Webhook processing лучше делать через Celery task:

```text
webhook endpoint
-> Celery queue incoming
-> incoming.process_message
```

## Будущий end-to-end flow

```text
OpenWA webhook
-> FastAPI webhook endpoint
-> verify signature
-> find messenger_channel
-> find client by chat_id
-> save messages(direction = incoming)
-> find active warmup
-> warmup.next_touch_at = now + inbound cooldown
-> claim warmup with processing_token
-> enqueue incoming.process_message(warmup_id, message_id, processing_token)
-> return 200 OK

incoming.process_message
-> build context
-> LLM decide
-> send_message / handoff_to_operator / complete_warmup / skip

if send_message:
-> create outbox_message_queue
-> Outbox Worker
-> Message Sender task
-> Messenger Adapter
```

