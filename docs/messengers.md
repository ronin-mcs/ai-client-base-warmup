# Messengers

Этот файл фиксирует модель подключения мессенджеров.

Первая реализация — WhatsApp через OpenWA, но слой называем `messengers`, чтобы позже добавить Telegram/Instagram без переименования половины проекта.

## Provider и channel

`messenger_provider` — это внешний сервис/инстанс, через который мы работаем с мессенджером.

Примеры:

```text
OpenWA Main
OpenWA Test
Telegram Bot API
Instagram Graph API
```

`messenger_channel` — это конкретный подключённый аккаунт/номер/бот/сессия внутри provider-а.

Примеры:

```text
WhatsApp номер отдела продаж
WhatsApp тестовый номер
Telegram bot @sales_bot
Instagram account @brand_sales
```

Связь:

```text
messenger_provider: OpenWA Main, max_sessions=10
  messenger_channel: WhatsApp номер отдела продаж
  messenger_channel: WhatsApp номер поддержки

messenger_provider: OpenWA Test, max_sessions=3
  messenger_channel: WhatsApp тестовый номер
```

## Почему providers храним сразу

OpenWA docs дают capacity guidance по сессиям на один instance. Поэтому нам полезно хранить лимит прямо в БД:

```text
messenger_providers.max_sessions
```

Так позже можно будет выбирать provider для новой WhatsApp-сессии не руками, а логикой:

```text
найти active provider
где count(channels) < max_sessions
создать channel там
```

## Таблицы

```text
messenger_providers
id
name
channel_type        whatsapp / telegram / instagram
provider            openwa / telegram_bot_api / instagram_graph
base_url
api_key_env_name
max_sessions
is_active
config_json
created_at
updated_at
```

Секретный API key пока не храним открытым текстом в БД. В provider лежит имя env-переменной:

```text
api_key_env_name = OPENWA_API_KEY
```

Сам ключ лежит в `.env`.

```text
messenger_channels
id
provider_id          foreign key -> messenger_providers.id
channel_type         whatsapp / telegram / instagram
name
status               created / connecting / ready / disconnected / failed
provider_channel_id  например OpenWA sessionId
external_phone       номер WhatsApp/аккаунта, если provider его вернул
display_name         pushName / имя аккаунта / имя бота
config_json
connected_at
last_active_at
last_error
created_at
updated_at
```

## Adapter files

```text
src/app/messengers/base.py
  Общий интерфейс MessengerAdapter.

src/app/messengers/openwa_adapter.py
  Реализация OpenWA через HTTP API.

src/app/messengers/dummy_adapter.py
  In-memory реализация без сетевых запросов для локальной разработки и тестов.
```

Адаптер для worker выбирается переменной окружения:

```text
MESSENGER_ADAPTER=openwa  # значение по умолчанию
MESSENGER_ADAPTER=dummy   # локальный прогон без OpenWA
```

Dummy-адаптер принимает сообщения, возвращает стабильный `external_message_id`
для одного `idempotency_key` и поддерживает базовый lifecycle каналов только в
памяти процесса.

Старый `src/app/whatsapp/adapter.py` больше не используется.
