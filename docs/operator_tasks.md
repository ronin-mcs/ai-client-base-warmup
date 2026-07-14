# Operator tasks

`operator_tasks` — таблица задач для реального оператора.

Она нужна, когда AI/LLM понимает, что не должен отвечать клиенту сам и нужно передать диалог человеку.

## Зачем нужна отдельная таблица

Технически можно было бы просто сделать:

```text
warmups.business_status = needs_operator
```

И операторский интерфейс искал бы такие warmups напрямую.

Но отдельная `operator_tasks` полезнее, потому что она хранит историю:

```text
почему передали оператору
когда передали
кто взял задачу
кто закрыл задачу
каким решением закрыли
какой комментарий оставил оператор
```

`warmups.business_status` отвечает на вопрос:

```text
что сейчас происходит с прогревом?
```

`operator_tasks` отвечает на вопрос:

```text
какая операторская работа была создана по этому прогреву?
```

## Когда создаётся operator_task

AI worker обрабатывает warmup и получает от LLM решение:

```text
handoff_to_operator
```

Тогда сервер должен сделать:

```text
1. warmup.business_status = needs_operator
2. warmup.processing_status = idle
3. warmup.processing_token = null
4. warmup.locked_until = null
5. создать operator_tasks(status = open)
6. создать notification для админки/оператора
```

После этого Scheduler Worker не должен брать этот warmup, потому что scheduler работает только с:

```text
business_status = active
```

Так мы не допускаем ситуации, когда с клиентом одновременно общаются LLM и реальный оператор.

## Колонки

```text
id             primary key
warmup_id      foreign key -> warmups.id, index
client_id      foreign key -> clients.id, index
campaign_id    foreign key -> campaigns.id, index
status         open / in_progress / resolved / cancelled, index
reason         text, nullable
assigned_to    string, nullable
resolved_by    string, nullable
resolution     continue_warmup / complete_warmup / cancel_warmup / manual_message_sent, nullable
comment        text, nullable
created_at     datetime
updated_at     datetime
resolved_at    datetime, nullable
```

Поля `assigned_to` и `resolved_by` пока можно оставить строками.
Когда появится таблица пользователей/операторов, их можно заменить на foreign key.

## Связи

```text
operator_tasks many -> 1 warmups
operator_tasks many -> 1 clients
operator_tasks many -> 1 campaigns
```

`warmup_id` — главный foreign key: задача оператора создаётся по конкретному прогреву.

`client_id` и `campaign_id` дублируют связи из warmup осознанно: так операторский список можно быстро фильтровать по клиенту/кампании без лишних join-ов в простых запросах.

## `operator_tasks.status`

```text
open
  Задача создана и ждёт оператора.

in_progress
  Оператор взял задачу в работу.

resolved
  Оператор закрыл задачу нормальным решением.

cancelled
  Операторская задача отменена как задача.
  Это не обязательно значит, что warmup cancelled.
```

## `operator_tasks.resolution`

`resolution` фиксирует, каким решением оператор закрыл задачу.

```text
continue_warmup
  Оператор решил вернуть клиента в автоматический прогрев.

complete_warmup
  Оператор решил завершить прогрев успешно.

cancel_warmup
  Оператор решил отменить прогрев.

manual_message_sent
  Оператор отправил ручное сообщение.
```

## Действия оператора

### 1. Continue warmup

Оператор считает, что дальше можно вернуть клиента в автоматический сценарий.

Изменения:

```text
operator_task.status = resolved
operator_task.resolution = continue_warmup
operator_task.resolved_at = now
warmup.business_status = active
```

`next_touch_id` и `next_touch_at` можно оставить как есть.

Если нужно отложить следующее касание, позже можно добавить отдельное поле/endpoint:

```text
next_touch_at = custom datetime
```

### 2. Complete warmup

Оператор считает, что прогрев успешно завершён.

Изменения:

```text
operator_task.status = resolved
operator_task.resolution = complete_warmup
operator_task.resolved_at = now
warmup.business_status = completed
warmup.next_touch_id = null
warmup.next_touch_at = null
warmup.processing_status = idle
warmup.processing_token = null
warmup.locked_until = null
```

### 3. Cancel warmup

Оператор отменяет прогрев вручную.

Изменения:

```text
operator_task.status = resolved
operator_task.resolution = cancel_warmup
operator_task.resolved_at = now
warmup.business_status = cancelled
warmup.next_touch_id = null
warmup.next_touch_at = null
warmup.processing_status = idle
warmup.processing_token = null
warmup.locked_until = null
```

Отличие от `completed`:

```text
completed  сценарий завершён нормально
cancelled  сценарий остановлен вручную раньше конца
```

### 4. Send manual message

Оператор пишет клиенту вручную.

API не должен напрямую вызывать messenger provider из HTTP request.
Лучше использовать уже существующий outbox flow:

```text
operator API
  -> создаёт outbox_message_queue
  -> message sender worker отправляет сообщение через MessengerAdapter
  -> сохраняется outgoing message в messages
```

После ручного сообщения warmup может остаться:

```text
business_status = needs_operator
```

Потом оператор отдельно выбирает:

```text
continue_warmup
complete_warmup
cancel_warmup
```

Если захотим считать отправку ручного сообщения отдельным завершением operator_task, можно поставить:

```text
operator_task.status = resolved
operator_task.resolution = manual_message_sent
```

Но для MVP лучше оставить задачу открытой после ручного сообщения, чтобы оператор явно решил, что делать дальше с прогревом.

## Минимальные endpoints позже

```text
GET  /api/v1/operator-tasks
GET  /api/v1/operator-tasks/{task_id}

POST /api/v1/operator-tasks/{task_id}/take
POST /api/v1/operator-tasks/{task_id}/send-message
POST /api/v1/operator-tasks/{task_id}/continue-warmup
POST /api/v1/operator-tasks/{task_id}/complete-warmup
POST /api/v1/operator-tasks/{task_id}/cancel-warmup
```

## Главное правило

```text
LLM/worker работает только с warmup.business_status = active.
Оператор работает с warmup.business_status = needs_operator.

## Current implementation note

When LLM returns `handoff_to_operator`, `warmup_processing` now does this in one DB transaction:

```text
1. warmup.business_status = needs_operator
2. warmup.processing_status = idle
3. warmup.processing_token = null
4. warmup.locked_until = null
5. create operator_tasks(status = open)
6. save LLM reason to operator_tasks.reason
7. create notifications(type = operator_task_created, status = unread)
```

Frontend can read this notification through `GET /api/v1/notifications?status=unread`.
```

Это правило защищает от ситуации, где клиенту одновременно пишет и AI, и человек.

## Handoff deduplication

When LLM returns `handoff_to_operator`, the service first checks whether the same warmup already has an active operator task:

```text
status in (open, in_progress)
```

If such task exists, the service returns the existing task and does not create a duplicate notification.

Rule:

```text
one active operator_task per warmup
```
