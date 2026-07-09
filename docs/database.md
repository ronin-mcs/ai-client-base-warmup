# Database

Текущая БД создаётся автоматически при старте приложения через SQLAlchemy `create_all()`.

По умолчанию используется SQLite:

```text
sqlite:///./app.db
```

Позже можно заменить БД через переменную окружения `DATABASE_URL`, например на PostgreSQL.

Важно: `create_all()` создаёт таблицы, если их ещё нет. Если таблица уже существует, он не обновляет её структуру. Для нормальных изменений схемы позже добавим Alembic-миграции.

Пока Alembic не подключён, для SQLite в `src/app/database.py` есть небольшой временный schema patch: он добавляет новые простые колонки в `warmups`, если локальная таблица уже существовала до изменения модели.

## Tables

### categories

Категории офферов.

Поля:

```text
id      primary key
name    string, unique, index
```

Связи:

```text
categories 1 → many offers
```

Ограничения:

```text
name должен быть уникальным
```

Индексы:

```text
name
```

## offers

Оффер: что продаём и основной скрипт/описание.

Поля:

```text
id           primary key
category_id  foreign key → categories.id, index
name         string, index
description  text, nullable
script       text, nullable
active_script_version_id integer, nullable, index
created_at   datetime
updated_at   datetime
```

Связи:

```text
offers many → 1 categories
offers 1 → many touches
offers 1 → many warmups
```

Ограничения:

```text
UNIQUE(category_id, name)
```

То есть внутри одной категории нельзя создать два оффера с одинаковым именем. В разных категориях одинаковые имена разрешены.

Индексы:

```text
category_id
name
active_script_version_id
```

`offers.script` хранит текущий активный текст скрипта для быстрого чтения.

История версий хранится отдельно в `offer_script_versions`.

## offer_script_versions

Версии скрипта оффера.

Поля:

```text
id         primary key
offer_id   foreign key → offers.id, index
version    integer
script     text
is_active  boolean, index
created_at datetime
```

Связи:

```text
offer_script_versions many → 1 offers
```

Ограничения:

```text
UNIQUE(offer_id, version)
```

Индексы:

```text
offer_id
is_active
offer_id + is_active
```

При `PUT /api/v1/offers/{offer_id}/script` создаётся новая активная версия.

При активации старой версии её текст копируется в `offers.script`, а `offers.active_script_version_id` обновляется.

## touches

Касания оффера. Каждое касание описывает один шаг прогрева.

Поля:

```text
id             primary key
offer_id       foreign key → offers.id, index
prompt         text
order_number   integer
delay_minutes  integer
created_at     datetime
updated_at     datetime
```

Связи:

```text
touches many → 1 offers
touches 1 → many warmups as next_touch
```

Ограничения:

```text
UNIQUE(offer_id, order_number)
```

То есть у одного оффера не может быть двух касаний с одинаковым порядковым номером.

Индексы:

```text
offer_id
offer_id + order_number
```

Индекс `offer_id + order_number` нужен worker-у, чтобы быстро найти следующее касание конкретного оффера.

API для таблицы:

```text
GET /api/v1/offers/{offer_id}/touch-sequence
PUT /api/v1/offers/{offer_id}/touch-sequence
```

## agents

AI-агенты как настройки стиля общения.

Поля:

```text
id               primary key
name             string, index
tone             text, nullable
description      text, nullable
client_approach  text, nullable
```

Связи:

```text
agents 1 → many warmups
```

Важно: агент не привязан напрямую к офферу. Конкретный агент назначается на `warmup`.

В MVP агент настраивается четырьмя текстовыми полями: `name`, `tone`, `description`, `client_approach`.

Индексы:

```text
name
```

## clients

Клиенты/контакты. Это именно человек или номер, а не процесс прогрева.

Поля:

```text
id            primary key
name          string, nullable
phone_encrypted text
phone_hash      string, unique, index
phone_region    string, nullable
phone_timezone  string, nullable
chat_id       string, unique, index
created_at    datetime
updated_at    datetime
```

Связи:

```text
clients 1 → many warmups
clients 1 → many messages
```

Ограничения:

```text
phone_hash должен быть уникальным
chat_id должен быть уникальным
```

Индексы:

```text
phone_hash
chat_id
```

`phone_encrypted` нужен, чтобы worker мог расшифровать номер перед отправкой сообщения в WhatsApp.

`phone_hash` нужен для поиска и дедупликации. Открытый номер телефона в БД не храним.

Эти индексы нужны, чтобы быстро находить клиента по hash номера или WhatsApp chat id.

## campaigns

Кампания — запуск прогрева по конкретному офферу.

Поля:

```text
id          primary key
name        string, index
offer_id    foreign key → offers.id, index
status      draft/running/paused/stopped/completed, index
created_at  datetime
updated_at  datetime
started_at  datetime, nullable
stopped_at  datetime, nullable
```

Статусы:

```text
draft      кампания создана, но ещё не запущена
running    worker может брать warmups этой кампании в обработку
paused     временно не берём warmups этой кампании
stopped    кампания остановлена вручную
completed  все warmups кампании завершены
```

Связи:

```text
campaigns many → 1 offers
campaigns 1 → many warmups
```

Индексы:

```text
name
offer_id
status
status + created_at
```

## warmups

Процесс прогрева конкретного клиента по конкретному офферу.

Это рабочая таблица для будущего worker-а.

Поля:

```text
id                primary key
client_id         foreign key → clients.id, index
offer_id          foreign key → offers.id, index
campaign_id       foreign key → campaigns.id, index
agent_id          foreign key → agents.id, nullable, index
next_touch_order  integer
next_touch_id     foreign key → touches.id, nullable, index
next_touch_at     datetime, nullable, index
processing_status idle / queued / processing, index
processing_token  string, nullable, index
locked_until      datetime, nullable, index
last_updated      datetime
is_completed      boolean, index
```

Связи:

```text
warmups many → 1 clients
warmups many → 1 offers
warmups many → 1 campaigns
warmups many → 1 agents
warmups many → 1 touches as next_touch
warmups 1 → many messages
```

Ограничения:

```text
UNIQUE(client_id, campaign_id)
```

То есть один и тот же клиент не может быть дважды добавлен в одну и ту же кампанию.

Индексы:

```text
client_id
offer_id
campaign_id
agent_id
next_touch_id
next_touch_at
processing_status
processing_token
locked_until
is_completed
is_completed + next_touch_at
campaign_id + is_completed + next_touch_at
campaign_id + is_completed + processing_status + next_touch_at + locked_until
```

Индекс `is_completed + next_touch_at` нужен worker-у для запроса вида:

```sql
SELECT *
FROM warmups
WHERE is_completed = false
AND next_touch_at <= now();
```

## messages

История сообщений по клиенту и прогреву.

Поля:

```text
id                   primary key
warmup_id            foreign key → warmups.id, nullable, index
client_id            foreign key → clients.id, index
direction            enum: incoming / outgoing
text                 text
idempotency_key      string, unique, nullable, index
external_message_id  string, unique, nullable, index
created_at           datetime, index
```

Связи:

```text
messages many → 1 clients
messages many → 1 warmups
```

Ограничения:

```text
idempotency_key должен быть уникальным, если он есть
external_message_id должен быть уникальным, если он есть
```

Индексы:

```text
warmup_id
client_id
idempotency_key
external_message_id
created_at
warmup_id + created_at
```

Индекс `warmup_id + created_at` нужен, чтобы быстро доставать историю диалога по конкретному прогреву в правильном порядке.

## outbox_message_queue

Очередь намерений на отправку сообщений во внешние системы.

Поля:

```text
id            primary key
type          enum: whatsapp_message, index
status        enum: pending / sending / sent / failed, index
payload_json  text
attempts      integer
last_error    text, nullable
created_at    datetime
updated_at    datetime
sent_at       datetime, nullable
```

Статусы:

```text
pending   сообщение ждёт отправки
sending   worker взял сообщение в обработку
sent      сообщение успешно отправлено
failed    отправка не удалась
```

Индексы:

```text
type
status
status + created_at
```

`payload_json` хранит данные для отправки, например:

```json
{
  "warmup_id": 12,
  "text": "Здравствуйте! Хотел уточнить..."
}
```

## jobs

Фоновые задачи, которые можно отслеживать и отменять.

Поля:

```text
id               primary key
type             enum: client_csv_import
status           enum: pending / running / completed / failed / cancelled
offer_id         foreign key → offers.id, nullable, index
total_count      integer
processed_count  integer
payload_json      text, nullable
error_message    text, nullable
created_at       datetime
updated_at       datetime
```

Индексы:

```text
type
status
offer_id
status + created_at
```

Сейчас используется для CSV-загрузки клиентов.

Для `client_csv_import` в `payload_json` хранятся не открытые номера, а уже подготовленные secured records:

```text
phone_encrypted
phone_hash
phone_region
phone_timezone
```

## Worker-updated fields

Некоторые поля меняются не через обычные CRUD endpoints, а фоновыми worker-ами:

```text
warmups.next_touch_order
warmups.next_touch_id
warmups.next_touch_at
warmups.processing_status
warmups.processing_token
warmups.locked_until
warmups.is_completed
campaigns.status
messages.external_message_id
outbox_message_queue.status
outbox_message_queue.sent_at
```

`messages.external_message_id` заполняется best-effort после отправки в WhatsApp. Если этот update упал, сообщение всё равно считается отправленным, а внешний id можно будет восстановить отдельным recovery-механизмом позже, если provider даст такую возможность.

## notifications

Уведомления для админского фронта.

Поля:

```text
id            primary key
type          enum: campaign_completed, index
status        enum: unread / read, index
title         string
message       text
payload_json  text, nullable
campaign_id   foreign key → campaigns.id, nullable, index
created_at    datetime, index
read_at       datetime, nullable
```

Сейчас используется для события `campaign_completed`: когда worker завершает campaign, он создаёт unread notification. Frontend может периодически читать `GET /api/v1/notifications?status=unread` и показывать уведомления.
