# API

Здесь фиксируем только уже реализованные endpoints.

Базовый prefix:

```text
/api/v1
```

## POST /api/v1/categories

Создаёт категорию.

Request body:

```json
{
  "name": "Недвижимость"
}
```

Success response:

```http
201 Created
```

```json
{
  "id": 1,
  "name": "Недвижимость"
}
```

Ошибки:

```text
409 Conflict
```

Если категория с таким именем уже существует.

```text
422 Unprocessable Entity
```

Если `name` пустой или не прошёл валидацию.

## DELETE /api/v1/categories/{category_id}

Удаляет категорию.

Success response:

```http
204 No Content
```

Ошибки:

```text
404 Not Found
```

Если категории нет.

```text
409 Conflict
```

Если у категории есть офферы. Сначала нужно удалить или перенести офферы.

## POST /api/v1/categories/{category_id}/offers

Создаёт оффер внутри категории.

Request body:

```json
{
  "name": "AI-прогрев старой базы",
  "description": "Оффер для реактивации клиентов",
  "script": "Пиши коротко, дружелюбно, без давления."
}
```

`description` и `script` можно не передавать.

Success response:

```http
201 Created
```

```json
{
  "id": 1,
  "category_id": 1,
  "name": "AI-прогрев старой базы",
  "description": "Оффер для реактивации клиентов",
  "script": "Пиши коротко, дружелюбно, без давления."
}
```

Ошибки:

```text
404 Not Found
```

Если категории нет.

```text
409 Conflict
```

Если внутри этой категории уже есть оффер с таким именем.

```text
422 Unprocessable Entity
```

Если `name` пустой или не прошёл валидацию.

## DELETE /api/v1/offers/{offer_id}

Удаляет оффер.

Success response:

```http
204 No Content
```

Ошибки:

```text
404 Not Found
```

Если оффера нет.

```text
409 Conflict
```

Если у оффера уже есть `warmups`. Удаление блокируется, чтобы worker не остался с прогревом, который ссылается на удалённый оффер.

## PATCH /api/v1/offers/{offer_id}

Частично обновляет оффер.

На этом endpoint-е не назначаем агента. Агент назначается на уровне `warmup`, а не на уровне `offer`.

Request body:

```json
{
  "name": "Новое название",
  "description": "Новое описание"
}
```

Можно передавать только одно поле:

```json
{
  "name": "Новое название"
}
```

Success response:

```http
200 OK
```

```json
{
  "id": 1,
  "category_id": 1,
  "name": "Новое название",
  "description": "Новое описание",
  "script": "Пиши коротко, дружелюбно, без давления."
}
```

Ошибки:

```text
400 Bad Request
```

Если request body пустой.

```text
404 Not Found
```

Если оффера нет.

```text
409 Conflict
```

Если новое имя уже занято другим оффером внутри этой же категории.

```text
422 Unprocessable Entity
```

Если `name` пустой или не прошёл валидацию.

## POST /api/v1/offers/{offer_id}/clients

Добавляет номера телефонов в оффер, создаёт новую `campaign` или использует переданную `campaign_id`, затем создаёт `warmups` внутри этой кампании.

Номера нормализуются, дедуплицируются по `phone_hash` и хранятся в БД как `phone_encrypted` + `phone_hash`.

Request body:

Вариант 1 — JSON:

```json
{
  "campaign_id": 1,
  "force_new_campaign": false,
  "phone_numbers": [
    "87001234567",
    "+7 701 234 56 78"
  ]
}
```

`campaign_id` необязательный. Если не передан — будет создана новая campaign.

`force_new_campaign` необязательный. Нужен только если система нашла уже существующую campaign с точно такой же базой номеров, но пользователь всё равно хочет создать новую campaign.

Вариант 2 — CSV через `multipart/form-data`:

```text
file=<clients.csv>
campaign_id=1
force_new_campaign=false
```

`campaign_id` и `force_new_campaign` в multipart тоже необязательные.

CSV-загрузка обрабатывается как job. Endpoint сразу возвращает `202 Accepted` и `job_id`.

Чтобы job реально обработалась, должен быть запущен Jobs Worker:

```bash
python -m app.workers.jobs_worker
```

По умолчанию Jobs Worker читает pending jobs из БД.

Если включён RabbitMQ:

```bash
JOBS_BROKER=rabbitmq python -m app.workers.jobs_worker --transport rabbitmq
```

PowerShell:

```powershell
$env:JOBS_BROKER = "rabbitmq"
python -m app.workers.jobs_worker --transport rabbitmq
```

При этом таблица `jobs` всё равно остаётся источником правды: RabbitMQ передаёт только `job_id`.

Поддерживаемые CSV-форматы:

```csv
phone_number
87001234567
+7 701 234 56 78
```

или:

```csv
name,phone
Ivan,87001234567
Anna,+7 701 234 56 78
```

Если заголовка нет, берём первую колонку:

```csv
87001234567
+7 701 234 56 78
```

Success response:

Для JSON:

```http
201 Created
```

```json
{
  "offer_id": 1,
  "campaign_id": 1,
  "received_count": 2,
  "unique_count": 2,
  "created_clients": 2,
  "existing_clients": 0,
  "created_warmups": 2,
  "existing_warmups": 0
}
```

Для CSV:

```http
202 Accepted
```

```json
{
  "job_id": 1,
  "status": "pending",
  "offer_id": 1,
  "campaign_id": 1,
  "total_count": 1000,
  "processed_count": 0
}
```

Поля ответа:

```text
received_count    сколько номеров пришло в request body
unique_count      сколько уникальных номеров осталось после нормализации и дедупликации
created_clients   сколько новых clients создано
existing_clients  сколько clients уже существовало
created_warmups   сколько новых warmups создано
existing_warmups  сколько warmups уже существовало
campaign_id       id созданной кампании
```

Ошибки:

```text
404 Not Found
```

Если оффера нет.

Также возвращается, если передан `campaign_id`, но campaign не найдена.

```text
409 Conflict
```

Если при параллельных запросах клиент или warmup уже был создан другим запросом.

Также возвращается, если:

```text
campaign_id принадлежит другому offer
```

Также возвращается, если `campaign_id` не передан, но такая же база номеров уже была загружена в другую campaign этого offer:

```json
{
  "detail": {
    "message": "Same client base already exists for this offer",
    "existing_campaign_id": 1,
    "hint": "Pass force_new_campaign=true to create a new campaign anyway"
  }
}
```

Если новую campaign всё равно нужно создать, повторите request с:

```json
{
  "force_new_campaign": true
}
```

или если campaign уже нельзя пополнять:

```text
Cannot add clients to campaign with status 'running'. Allowed statuses: draft, paused, stopped
```

Пополнение разрешено только для campaign со статусами:

```text
draft
paused
stopped
```

Для `running` запрещаем, потому что кампания уже обрабатывается worker-ом и пополнение базы на ходу может быть неожиданным. Для `completed` запрещаем, потому что кампания уже завершена.

```text
422 Unprocessable Entity
```

Если список номеров пустой или один из номеров невалидный.

Также возвращается, если `campaign_id` передан не числом или меньше 1.

## GET /api/v1/offers/{offer_id}/script

Возвращает текущий активный скрипт оффера.

Success response:

```http
200 OK
```

```json
{
  "offer_id": 1,
  "script": "Текущий текст скрипта",
  "active_version": 2
}
```

Если скрипта ещё нет:

```json
{
  "offer_id": 1,
  "script": null,
  "active_version": null
}
```

## PUT /api/v1/offers/{offer_id}/script

Создаёт новую активную версию скрипта.

Request body:

```json
{
  "script": "Новый текст скрипта"
}
```

Success response:

```http
200 OK
```

```json
{
  "id": 3,
  "offer_id": 1,
  "version": 3,
  "script": "Новый текст скрипта",
  "is_active": true
}
```

Лог-событие:

```text
offer_script_version_created offer_id=<id> version=<version> script_version_id=<id>
```

## GET /api/v1/offers/{offer_id}/script/versions

Возвращает список версий скрипта.

Success response:

```json
[
  {
    "id": 2,
    "offer_id": 1,
    "version": 2,
    "script": "Текст второй версии",
    "is_active": true
  },
  {
    "id": 1,
    "offer_id": 1,
    "version": 1,
    "script": "Текст первой версии",
    "is_active": false
  }
]
```

## GET /api/v1/offers/{offer_id}/script/versions/{version}

Возвращает конкретную версию скрипта.

## POST /api/v1/offers/{offer_id}/script/versions/{version}/activate

Делает указанную версию активной.

При активации:

```text
1. Все версии этого offer становятся is_active=false.
2. Выбранная версия становится is_active=true.
3. offers.script обновляется текстом выбранной версии.
4. offers.active_script_version_id обновляется id выбранной версии.
```

Лог-событие:

```text
offer_script_version_activated offer_id=<id> version=<version> script_version_id=<id>
```

Ошибки для script endpoints:

```text
404 Not Found
```

Если оффер или версия скрипта не найдены.

```text
422 Unprocessable Entity
```

Если `script` пустой.

## GET /api/v1/offers/{offer_id}/touch-sequence

Возвращает цепочку касаний оффера.

Success response:

```http
200 OK
```

```json
{
  "offer_id": 1,
  "steps": [
    {
      "id": 1,
      "order_number": 1,
      "prompt": "Первое касание",
      "delay_minutes": 0
    },
    {
      "id": 2,
      "order_number": 2,
      "prompt": "Мягкое напоминание",
      "delay_minutes": 1440
    }
  ]
}
```

Если касаний ещё нет, вернётся пустой список:

```json
{
  "offer_id": 1,
  "steps": []
}
```

Ошибки:

```text
404 Not Found
```

Если оффера нет.

## PUT /api/v1/offers/{offer_id}/touch-sequence

Полностью заменяет цепочку касаний оффера.

Request body:

```json
{
  "steps": [
    {
      "order_number": 1,
      "prompt": "Первое касание",
      "delay_minutes": 0
    },
    {
      "order_number": 2,
      "prompt": "Мягкое напоминание",
      "delay_minutes": 1440
    }
  ]
}
```

Success response:

```http
200 OK
```

```json
{
  "offer_id": 1,
  "steps": [
    {
      "id": 1,
      "order_number": 1,
      "prompt": "Первое касание",
      "delay_minutes": 0
    }
  ]
}
```

Лог-событие:

```text
touch_sequence_updated offer_id=<id> steps_count=<count>
```

Ошибки:

```text
404 Not Found
```

Если оффера нет.

```text
409 Conflict
```

Если внутри request body повторяется `order_number`.

```text
422 Unprocessable Entity
```

Если `steps` пустой, больше 15 элементов, `prompt` пустой, `order_number` вне диапазона 1–15 или `delay_minutes` меньше 0.

## POST /api/v1/agents

Создаёт AI-агента.

Request body:

```json
{
  "name": "Анна",
  "tone": "дружелюбный",
  "description": "Помогает прогревать клиентов",
  "client_approach": "Мягко задаёт вопросы и ведёт к офферу"
}
```

Success response:

```http
201 Created
```

```json
{
  "id": 1,
  "name": "Анна",
  "tone": "дружелюбный",
  "description": "Помогает прогревать клиентов",
  "client_approach": "Мягко задаёт вопросы и ведёт к офферу"
}
```

## GET /api/v1/agents

Возвращает список агентов.

## GET /api/v1/agents/{agent_id}

Возвращает одного агента.

Ошибки:

```text
404 Not Found
```

Если агента нет.

## PATCH /api/v1/agents/{agent_id}

Частично обновляет агента. Можно передать одно или несколько полей.

Request body:

```json
{
  "tone": "спокойный",
  "description": null
}
```

Ошибки:

```text
400 Bad Request
```

Если не передано ни одного поля.

```text
404 Not Found
```

Если агента нет.

## DELETE /api/v1/agents/{agent_id}

Удаляет агента.

Success response:

```http
204 No Content
```

Ошибки:

```text
404 Not Found
```

Если агента нет.

```text
409 Conflict
```

Если агент уже используется в `warmups`.

## POST /api/v1/campaigns/{campaign_id}/start

Запускает campaign: переводит `status` в `running`.

Разрешённые исходные статусы:

```text
draft
paused
stopped
```

Если `started_at` ещё пустой, ставит текущее время.

## POST /api/v1/campaigns/{campaign_id}/pause

Ставит campaign на паузу: переводит `status` из `running` в `paused`.

## POST /api/v1/campaigns/{campaign_id}/resume

Возобновляет campaign: переводит `status` в `running`.

Разрешённые исходные статусы:

```text
paused
stopped
```

Если `started_at` ещё пустой, ставит текущее время.

## POST /api/v1/campaigns/{campaign_id}/stop

Останавливает campaign: переводит `status` в `stopped`.

Разрешённые исходные статусы:

```text
draft
running
paused
```

Ставит `stopped_at` в текущее время.

Ошибки для campaign control endpoints:

```text
404 Not Found
```

Если campaign не найдена.

```text
409 Conflict
```

Если переход статуса запрещён.

## GET /api/v1/jobs/{job_id}

Возвращает статус фоновой задачи.

Success response:

```http
200 OK
```

```json
{
  "id": 1,
  "type": "client_csv_import",
  "status": "running",
  "offer_id": 1,
  "total_count": 1000,
  "processed_count": 250,
  "error_message": null
}
```

Ошибки:

```text
404 Not Found
```

Если job не найден.

## POST /api/v1/jobs/{job_id}/cancel

Отменяет фоновую задачу.

Идея:

```text
API меняет job.status на cancelled
Jobs Worker периодически проверяет status
если status = cancelled, Jobs Worker аккуратно останавливает обработку
```

Подходит для:

```text
CSV import
campaign start/stop
массовая отправка касаний
долгие LLM-задачи
```

Success response:

```http
200 OK
```

```json
{
  "id": 1,
  "type": "client_csv_import",
  "status": "cancelled",
  "offer_id": 1,
  "total_count": 1000,
  "processed_count": 250,
  "error_message": null
}
```

Ошибки:

```text
404 Not Found
```

Если job не найден.

```text
409 Conflict
```

Если job уже `completed`, `failed` или `cancelled`.

## GET /api/v1/notifications

Возвращает уведомления для админского фронта.

Query params:

```text
status  optional: unread / read
limit   optional: 1..200, default 50
```

Пример:

```http
GET /api/v1/notifications?status=unread
```

Success response:

```json
[
  {
    "id": 1,
    "type": "campaign_completed",
    "status": "unread",
    "title": "Campaign completed",
    "message": "Campaign \"July base\" completed",
    "payload_json": "{\"campaign_id\": 12}",
    "campaign_id": 12,
    "created_at": "2026-07-09T12:00:00",
    "read_at": null
  }
]
```

## POST /api/v1/notifications/{notification_id}/read

Помечает уведомление прочитанным.

Success response:

```json
{
  "id": 1,
  "type": "campaign_completed",
  "status": "read",
  "title": "Campaign completed",
  "message": "Campaign \"July base\" completed",
  "payload_json": "{\"campaign_id\": 12}",
  "campaign_id": 12,
  "created_at": "2026-07-09T12:00:00",
  "read_at": "2026-07-09T12:01:00"
}
```

Ошибки:

```text
404 Not Found
```

Если notification не найден.

## GET /api/v1/operator-tasks

Returns operator tasks.

Query params:

```text
status       optional: open / in_progress / resolved / cancelled
assigned_to  optional operator id
limit        optional: 1..200, default 50
```

Success response:

```json
[
  {
    "id": 1,
    "warmup_id": 10,
    "client_id": 5,
    "campaign_id": 2,
    "status": "open",
    "reason": "Client asked for a human operator",
    "assigned_to": null,
    "resolved_by": null,
    "resolution": null,
    "comment": null,
    "created_at": "2026-07-14T12:00:00",
    "updated_at": "2026-07-14T12:00:00",
    "resolved_at": null
  }
]
```

## GET /api/v1/operator-tasks/{task_id}

Returns one operator task.

Errors:

```text
404 Not Found
```

## POST /api/v1/operator-tasks/{task_id}/assign

Atomically assigns an open task to an operator.

Request:

```json
{
  "operator_id": "operator_123"
}
```

Race protection:

```sql
UPDATE operator_tasks
SET status = 'in_progress', assigned_to = :operator_id
WHERE id = :task_id
  AND status = 'open'
  AND assigned_to IS NULL
```

If another operator already assigned the task, returns:

```text
409 Conflict
```

## POST /api/v1/operator-tasks/{task_id}/reassign

Reassigns an in_progress task to another operator.

Request:

```json
{
  "operator_id": "operator_456"
}
```

Returns `409 Conflict` if task is not `in_progress`.

## POST /api/v1/operator-tasks/{task_id}/resolve

Atomically resolves an in_progress task.

Request:

```json
{
  "operator_id": "operator_123",
  "resolution": "continue_warmup",
  "comment": "Answered manually, AI can continue"
}
```

Resolution values:

```text
continue_warmup
complete_warmup
cancel_warmup
manual_message_sent
```

Race protection:

```sql
UPDATE operator_tasks
SET status = 'resolved', resolution = :resolution, resolved_by = :operator_id
WHERE id = :task_id
  AND status = 'in_progress'
```

After successful resolve, warmup is updated according to resolution:

```text
continue_warmup  -> warmup.business_status = active
complete_warmup  -> warmup.business_status = completed
cancel_warmup    -> warmup.business_status = cancelled
manual_message_sent -> task resolved only, warmup status is unchanged
```

### Notification type: operator_task_created

Created when LLM delegates a warmup to a human operator.

Example notification:

```json
{
  "id": 2,
  "type": "operator_task_created",
  "status": "unread",
  "title": "New operator task",
  "message": "Client asked for a human operator",
  "payload_json": "{\"operator_task_id\":15,\"warmup_id\":123,\"client_id\":5,\"campaign_id\":2}",
  "campaign_id": 2,
  "created_at": "2026-07-14T12:00:00",
  "read_at": null
}
```
