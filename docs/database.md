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

## messenger_providers

Внешние provider-инстансы, через которые мы подключаем мессенджеры.

Для WhatsApp первая реализация — OpenWA instance.

Поля:

```text
id                primary key
name              string, unique, index
channel_type      whatsapp / telegram / instagram, index
provider          openwa / telegram_bot_api / instagram_graph, index
base_url          string
api_key_env_name  string, nullable
max_sessions      integer
is_active         boolean, index
config_json       text, nullable
created_at        datetime
updated_at        datetime
```

`max_sessions` нужен, чтобы не перегружать один OpenWA instance большим количеством WhatsApp-сессий.

`api_key_env_name` хранит имя переменной окружения, а не сам секретный ключ.

Индексы:

```text
name
channel_type
provider
is_active
is_active + channel_type
```

## messenger_channels

Конкретные подключённые аккаунты/номера/сессии внутри provider-а.

Для OpenWA `provider_channel_id` — это OpenWA `sessionId`.

Поля:

```text
id                   primary key
provider_id          foreign key → messenger_providers.id, index
channel_type         whatsapp / telegram / instagram, index
name                 string, index
status               created / connecting / ready / disconnected / failed, index
provider_channel_id  string, nullable, index
external_phone       string, nullable, index
display_name         string, nullable
config_json          text, nullable
connected_at         datetime, nullable
last_active_at       datetime, nullable
last_error           text, nullable
created_at           datetime
updated_at           datetime
```

Ограничения:

```text
UNIQUE(provider_id, provider_channel_id)
```

Индексы:

```text
provider_id
channel_type
name
status
provider_channel_id
external_phone
provider_id + status
```

## llm_providers

Внешние LLM-сервисы, куда backend ходит за решением/генерацией.

Примеры:

```text
OpenAI Main
Anthropic Backup
OpenRouter Test
Local Ollama
```

Поля:

```text
id                primary key
name              string, unique, index
provider          openai / anthropic / openrouter / local, index
base_url          string, nullable
api_key_env_name  string, nullable
is_active         boolean, index
created_at        datetime
updated_at        datetime
```

Роль колонок:

```text
name
  Человеческое имя provider-а в админке.

provider
  Тип provider-а. По нему backend выбирает adapter:
  openai -> OpenAiLlmAdapter
  anthropic -> Anthropic adapter в будущем
  openrouter -> OpenRouter adapter в будущем
  local -> локальный adapter в будущем

base_url
  Адрес API. Для обычного OpenAI может быть null.
  Для OpenRouter или локальной модели здесь будет URL.

api_key_env_name
  Имя переменной окружения с секретным ключом.
  Сам API key в БД не храним открытым текстом.

is_active
  Можно временно выключить provider без удаления.
```

Индексы:

```text
name
provider
is_active
is_active + provider
```

## llm_models

Конкретные модели и настройки генерации внутри LLM provider-а.

Provider — это "куда ходим". Model — это "какую модель и с какими параметрами используем".

Поля:

```text
id                 primary key
provider_id        foreign key → llm_providers.id, index
name               string, index
model              string, index
is_default         boolean, index
temperature        float, nullable
max_output_tokens  integer, nullable
config_json        text, nullable
created_at         datetime
updated_at         datetime
```

Роль колонок:

```text
provider_id
  Связь с llm_providers.

name
  Человеческое имя настройки, например GPT Warmup Fast.

model
  Реальное имя модели у provider-а, например gpt-4.1-mini.

is_default
  Модель по умолчанию для AI worker-а.

temperature
  Насколько ответ будет вариативным.
  Для прогрева обычно держим низко/средне: 0.2-0.7.

max_output_tokens
  Ограничение длины ответа, чтобы LLM не писала простыню в WhatsApp.

config_json
  Редкие provider-specific настройки, которые не хочется превращать в отдельные колонки.
```

Ограничения:

```text
UNIQUE(provider_id, name)
```

Индексы:

```text
provider_id
name
model
is_default
provider_id + is_default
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
business_status   active / needs_operator / paused / completed / failed / cancelled, index
processing_status idle / queued / processing, index
processing_token  string, nullable, index
locked_until      datetime, nullable, index
processing_attempts integer, default 0
last_error        text, nullable
last_error_at     datetime, nullable
last_updated      datetime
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

### `business_status`

`business_status` описывает бизнес-состояние прогрева. Это ответ на вопрос:

```text
что сейчас должно происходить с этим клиентом в этой campaign?
```

Значения:

```text
active
  Прогрев активен. Scheduler Worker может брать warmup в обработку,
  если campaign.status = running и next_touch_at <= now.

needs_operator
  Нужен реальный оператор. Scheduler Worker не должен брать такой warmup.
  Это состояние будет ставить AI worker, если LLM решила делегировать диалог человеку.

paused
  Прогрев временно остановлен вручную. Scheduler Worker не берёт warmup,
  пока оператор/админ не вернёт его в active.

completed
  Прогрев завершён успешно: цепочка касаний закончилась или оператор завершил вручную.
  Scheduler Worker не берёт warmup.

failed
  Прогрев остановлен из-за ошибки: например, нет chat_id, сломана конфигурация,
  несколько раз упала отправка или LLM. Scheduler Worker не берёт warmup автоматически.

cancelled
  Прогрев отменён вручную. Отличается от completed: сценарий не дошёл до нормального конца.
```

Главное правило:

```text
Scheduler Worker работает только с business_status = active.
Operator flow работает с business_status = needs_operator.
```

Поэтому если клиент передан оператору, LLM и реальный человек не должны одновременно писать клиенту.

### `processing_status`

`processing_status` описывает не бизнес-состояние, а технический lock worker-а. Это ответ на вопрос:

```text
занял ли этот warmup какой-то background worker прямо сейчас?
```

Значения:

```text
idle
  Warmup свободен. Scheduler Worker может попробовать его забрать.

queued
  Scheduler Worker уже сделал atomic claim и отправил Celery task,
  но AI worker ещё не начал обработку.

processing
  AI worker уже начал обработку warmup.
```

`processing_token` хранит UUID claim-а. Celery task получает `warmup_id + processing_token` и перед работой проверяет, что token в БД всё ещё совпадает. Это защищает от старых/дублирующихся задач.

`locked_until` хранит время, до которого claim считается живым. Если worker умер, lock не остаётся вечным: после `locked_until` Scheduler Worker может попробовать забрать warmup заново.

`processing_attempts` считает попытки обработки текущего claim-а. При новом
claim scheduler сбрасывает счётчик в `0`, а AI worker увеличивает его при
переходе `queued -> processing`.

`last_error` и `last_error_at` хранят последнюю контролируемую ошибку LLM.
Постоянная ошибка переводит warmup в `business_status = failed`, очищает
processing token/lock и исключает автоматический повтор scheduler-ом. При
временной ошибке warmup возвращается в `processing_status = queued` с тем же
token и ожидает Celery retry.

Примеры нормальных сочетаний:

```text
business_status = active
processing_status = idle
  Прогрев активен и свободен для scheduler-а.

business_status = active
processing_status = processing
  Прогрев активен, AI worker прямо сейчас его обрабатывает.

business_status = needs_operator
processing_status = idle
  Прогрев ждёт оператора, worker его не трогает.

business_status = completed
processing_status = idle
  Прогрев завершён.
```

Индексы:

```text
client_id
offer_id
campaign_id
agent_id
next_touch_id
next_touch_at
business_status
processing_status
processing_token
locked_until
business_status + next_touch_at
campaign_id + business_status + next_touch_at
campaign_id + business_status + processing_status + next_touch_at + locked_until
```

Индекс `business_status + next_touch_at` нужен worker-у для запроса вида:

```sql
SELECT *
FROM warmups
WHERE business_status = 'active'
AND next_touch_at <= now();
```

## operator_tasks

Задачи для реального оператора.

Таблица создаётся, когда AI/LLM решает, что диалог нужно передать человеку.

Поля:

```text
id             primary key
warmup_id      foreign key → warmups.id, index
client_id      foreign key → clients.id, index
campaign_id    foreign key → campaigns.id, index
status         open / in_progress / resolved / cancelled, index
reason         text, nullable
assigned_to    string, nullable, index
resolved_by    string, nullable, index
resolution     continue_warmup / complete_warmup / cancel_warmup / manual_message_sent, nullable, index
comment        text, nullable
created_at     datetime
updated_at     datetime
resolved_at    datetime, nullable
```

Связи:

```text
operator_tasks many → 1 warmups
operator_tasks many → 1 clients
operator_tasks many → 1 campaigns
```

### `status`

`status` показывает состояние самой операторской задачи.

```text
open
  Задача создана и ждёт оператора.

in_progress
  Оператор взял задачу в работу.

resolved
  Оператор закрыл задачу нормальным решением.

cancelled
  Операторская задача отменена как задача.
  Это не обязательно значит, что warmup.business_status = cancelled.
```

### `resolution`

`resolution` показывает, каким решением оператор закрыл задачу.

```text
continue_warmup
  Вернуть warmup в автоматический прогрев:
  warmup.business_status = active.

complete_warmup
  Завершить прогрев успешно:
  warmup.business_status = completed.

cancel_warmup
  Отменить прогрев вручную:
  warmup.business_status = cancelled.

manual_message_sent
  Оператор отправил ручное сообщение.
  Для MVP задача может остаться open после ручного сообщения,
  чтобы оператор отдельно решил continue/complete/cancel.
```

Индексы:

```text
warmup_id
client_id
campaign_id
status
assigned_to
resolved_by
resolution
status + created_at
assigned_to + status
warmup_id + status
```

Главная архитектурная связь:

```text
warmups.business_status = needs_operator
  значит Scheduler Worker не берёт этот warmup.

operator_tasks.status = open / in_progress
  значит операторский интерфейс должен показать задачу человеку.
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
warmups.business_status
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
type          enum: campaign_completed / operator_task_created, index
status        enum: unread / read, index
title         string
message       text
payload_json  text, nullable
campaign_id   foreign key → campaigns.id, nullable, index
created_at    datetime, index
read_at       datetime, nullable
```

Сейчас используется для события `campaign_completed`: когда worker завершает campaign, он создаёт unread notification. Frontend может периодически читать `GET /api/v1/notifications?status=unread` и показывать уведомления.

### Current notification types

```text
campaign_completed
  Created when campaign is completed by worker flow.

operator_task_created
  Created when LLM returns handoff_to_operator and operator_task is created.
```

Frontend can periodically read unread notifications:

```http
GET /api/v1/notifications?status=unread
```
