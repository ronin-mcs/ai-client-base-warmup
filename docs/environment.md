# Переменные окружения

Этот документ описывает переменные окружения, которые фактически читает
приложение, и объясняет, для чего нужна каждая из них.

## Что такое `.env`

`.env` — локальный текстовый файл с настройками процесса:

```text
VARIABLE_NAME=value
ANOTHER_VARIABLE=value
```

В файл записываются только пары `ИМЯ=значение`. PowerShell-синтаксис вида
`$env:NAME = "value"` в `.env` записывать не нужно.

Файл `.env` уже исключён из Git через `.gitignore`. В нём могут находиться
секреты, поэтому его нельзя коммитить или пересылать вместе с исходным кодом.

Важно: приложение читает окружение через `os.getenv`, но самостоятельно файл
`.env` пока не загружает. Для API файл можно передать Uvicorn явно:

```powershell
uvicorn app.main:app --reload --env-file .env
```

Celery и обычные `python -m ...` процессы должны получить те же переменные из
окружения терминала. Позже для локального запуска стоит добавить единый
PowerShell-скрипт, который загрузит `.env` и запустит все процессы.

## Минимальный `.env` для локального сквозного теста

```dotenv
DATABASE_URL=sqlite:///./app.db

CELERY_BROKER_URL=amqp://guest:guest@localhost:5672//
RABBITMQ_URL=amqp://guest:guest@localhost:5672/%2F
RABBITMQ_JOBS_QUEUE=jobs
JOBS_BROKER=db

MESSENGER_ADAPTER=dummy

OPENAI_API_KEY=replace-with-real-key
OPENAI_MODEL=gpt-4.1-mini
```

`OPENAI_API_KEY` можно не задавать только в том случае, если вместо настоящего
OpenAI-адаптера используется dummy LLM adapter.

## База данных

### `DATABASE_URL`

Строка подключения к основной базе данных. Её используют API, scheduler,
Celery tasks и остальные workers — все процессы должны смотреть в одну базу.

Значение по умолчанию:

```dotenv
DATABASE_URL=sqlite:///./app.db
```

Для локального MVP этого достаточно. В production переменная будет указывать
на PostgreSQL.

## Celery и RabbitMQ

### `CELERY_BROKER_URL`

Адрес RabbitMQ, который использует Celery для очередей `warmups` и `messages`.

Локальное значение:

```dotenv
CELERY_BROKER_URL=amqp://guest:guest@localhost:5672//
```

Если переменная не задана, Celery использует `RABBITMQ_URL`, а затем встроенное
значение для локального RabbitMQ.

### `RABBITMQ_URL`

Адрес RabbitMQ для собственного RabbitMQ adapter, который обслуживает очередь
фоновых jobs. Также является fallback для `CELERY_BROKER_URL`.

Локальное значение:

```dotenv
RABBITMQ_URL=amqp://guest:guest@localhost:5672/%2F
```

`%2F` обозначает стандартный RabbitMQ virtual host `/`.

### `RABBITMQ_JOBS_QUEUE`

Имя очереди фоновых jobs, например импорта CSV.

Значение по умолчанию:

```dotenv
RABBITMQ_JOBS_QUEUE=jobs
```

### `JOBS_BROKER`

Определяет, откуда Jobs Worker получает сигнал о новых jobs:

```dotenv
JOBS_BROKER=db
```

- `db` — worker периодически читает таблицу `jobs`; значение по умолчанию.
- `rabbitmq` — worker слушает очередь RabbitMQ.

Для первого локального теста можно оставить `db`. RabbitMQ всё равно нужен
Celery для обработки warmups и отправки сообщений.

## Messenger

### `MESSENGER_ADAPTER`

Выбирает реализацию отправки сообщений:

```dotenv
MESSENGER_ADAPTER=dummy
```

- `dummy` — ничего не отправляет наружу; использовать при разработке.
- `openwa` — отправляет сообщения через OpenWA; значение по умолчанию.

### `OPENWA_BASE_URL`

Базовый URL HTTP API OpenWA. Используется только при
`MESSENGER_ADAPTER=openwa`.

Значение по умолчанию:

```dotenv
OPENWA_BASE_URL=http://localhost:2785/api
```

### `OPENWA_API_KEY`

Секретный API key OpenWA. Обязателен при использовании OpenWA.

```dotenv
OPENWA_API_KEY=replace-with-real-key
```

### `OPENWA_DEFAULT_SESSION_ID`

Идентификатор OpenWA-сессии, через которую отправляются сообщения, если
конкретный channel не передан в вызов adapter-а. Обязателен для текущего
исходящего потока через OpenWA.

```dotenv
OPENWA_DEFAULT_SESSION_ID=replace-with-session-id
```

## LLM

### `OPENAI_API_KEY`

Секретный ключ OpenAI API. Нужен настоящему OpenAI LLM adapter-у.

```dotenv
OPENAI_API_KEY=replace-with-real-key
```

### `OPENAI_MODEL`

Модель, которую LLM adapter использует по умолчанию.

Текущее значение по умолчанию:

```dotenv
OPENAI_MODEL=gpt-4.1-mini
```

### `OPENAI_BASE_URL`

Необязательный адрес OpenAI-compatible gateway или proxy. Для прямого вызова
OpenAI переменную задавать не нужно.

```dotenv
OPENAI_BASE_URL=https://example-llm-gateway.local/v1
```

## Защита телефонных номеров

### `PHONE_HASH_SECRET`

Секрет HMAC, используемый для стабильного хеша нормализованного номера. Хеш
позволяет искать дубликаты, не раскрывая сам номер.

Переменная обязательна. Без неё API и workers завершают запуск с ошибкой,
чтобы один и тот же номер не получил несовместимые hash-значения:

```dotenv
PHONE_HASH_SECRET=replace-with-long-random-secret
```

После появления данных менять этот секрет нельзя без пересчёта сохранённых
хешей.

### `PHONE_ENCRYPTION_KEY`

Fernet-ключ для шифрования и расшифровки телефонных номеров. Переменная
обязательна; встроенного dev-ключа нет. Без ключа или при невалидном значении
API и workers завершают запуск с понятной ошибкой.

Сгенерировать ключ можно так:

```powershell
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Затем сохранить результат:

```dotenv
PHONE_ENCRYPTION_KEY=generated-fernet-key
```

Потеря или смена этого ключа сделает ранее зашифрованные номера нечитаемыми.

## Переменные запуска, не являющиеся настройками приложения

### `PYTHONPATH`

При запуске проекта без установки как Python package модуль `app` находится в
каталоге `src`, поэтому терминалу может понадобиться:

```powershell
$env:PYTHONPATH = "src"
```

Эта переменная не является бизнес-настройкой и обычно не хранится в `.env`.
Она не нужна, если проект установлен командой `pip install -e .`.

## Что обязательно для текущего локального теста

При RabbitMQ в Docker, Python-процессах на Windows и dummy messenger достаточно:

```dotenv
CELERY_BROKER_URL=amqp://guest:guest@localhost:5672//
RABBITMQ_URL=amqp://guest:guest@localhost:5672/%2F
MESSENGER_ADAPTER=dummy
OPENAI_API_KEY=replace-with-real-key
PHONE_HASH_SECRET=replace-with-long-random-secret
PHONE_ENCRYPTION_KEY=generated-fernet-key
```

Оба телефонных секрета должны оставаться неизменными после появления клиентских
данных. Их смена требует миграции сохранённых hash-значений и шифротекста.
