# Future TODO

Этот файл хранит идеи и задачи, которые не делаем прямо сейчас, но не хотим потерять.

## Messenger layer

Позже нужно добавить:

```text
1. Таблицу messenger_channels.
2. Enum/type для messenger channel:
   - whatsapp
   - telegram
   - instagram
3. Enum/provider:
   - openwa
   - telegram_bot_api
   - instagram_graph_api
4. Status для channel:
   - created
   - connecting
   - ready
   - disconnected
   - failed
5. Общий MessengerAdapter interface.
6. OpenWaMessengerAdapter как первую реализацию.
7. Endpoints для управления каналами:
   - POST /api/v1/messenger-channels
   - GET /api/v1/messenger-channels
   - GET /api/v1/messenger-channels/{channel_id}
   - POST /api/v1/messenger-channels/{channel_id}/connect
   - POST /api/v1/messenger-channels/{channel_id}/disconnect
   - GET /api/v1/messenger-channels/{channel_id}/status
   - GET /api/v1/messenger-channels/{channel_id}/qr
8. Привязку campaign или offer к messenger_channel_id.
9. Message Sender Worker должен выбирать adapter по channel.provider.
10. Webhook endpoint для входящих сообщений от OpenWA.
11. Проверку подписи webhook от OpenWA.
12. Позже, если появится несколько provider-инстансов, добавить messenger_providers.
13. Авторизацию/подключение messenger channel:
   - для WhatsApp/OpenWA: QR code или pairing code;
   - хранить status подключения;
   - уметь показывать QR в API;
   - уметь переподключать channel, если сессия слетела.
14. Улучшить idempotency key для outgoing messages:
   - сейчас ключ может строиться от `outbox_message.id`;
   - если потом чистить `outbox_message_queue`, старые id теоретически могут переиспользоваться;
   - лучше добавить стабильный ключ, например `outbox_message:{created_date}:{uuid}`;
   - этот ключ хранить в `outbox_message_queue.idempotency_key`;
   - затем копировать его в `messages.idempotency_key`;
   - так очистка outbox не создаст конфликтов со старыми messages.
```

Главная мысль: `messenger_channels` — это список наших подключённых точек отправки. Без него система будет знать только один глобальный WhatsApp из `.env`, а это быстро станет неудобно при нескольких номерах или мессенджерах.

## Operator permissions / RBAC

Later we need access control for operator and admin roles.

Goal:

```text
operator
  can access only operator-task endpoints needed for daily work
  can list/get assigned or open tasks
  can assign/reassign only according to rules
  can resolve tasks they are allowed to work with
  cannot manage campaigns/offers/agents/system settings

admin / superadmin
  can manage operators and roles
  can grant/revoke permissions
  can see all operator tasks
  can manage campaigns/offers/agents/messenger/LLM settings
```

Possible future tables:

```text
users
roles
permissions
user_roles
role_permissions
```

For MVP we can keep `operator_id` as a string in requests, but later it should come from auth context/JWT instead of request body.

## PostgreSQL constraint for operator task deduplication

When we move from SQLite/create_all to PostgreSQL + Alembic, add a partial unique index to prevent duplicate active operator tasks for the same warmup.

Rule:

```text
one active operator_task per warmup
```

Active statuses:

```text
open
in_progress
```

PostgreSQL index:

```sql
CREATE UNIQUE INDEX uq_operator_tasks_one_active_per_warmup
ON operator_tasks(warmup_id)
WHERE status IN ('open', 'in_progress');
```

Why:

```text
Python-level deduplication is useful for MVP, but DB-level constraint is safer under retries/races.
```

## LLM failure notifications and recovery UI

Базовая graceful-обработка LLM ошибок реализована: постоянные ошибки переводят
warmup в `failed`, временные получают Celery retry с backoff, а причина и число
попыток сохраняются в `warmups`.

Позже нужно добавить:

```text
1. Notification для администратора после permanent failure или исчерпания retry.
2. API/UI со списком failed warmups и last_error.
3. Действие «исправить конфигурацию и повторить», которое безопасно переводит
   warmup из failed обратно в active + idle.
4. Метрики по типам LLM ошибок, retry и exhausted retries.
5. Circuit breaker на уровне provider-а, чтобы при общей проблеме с ключом или
   billing не ставить в failed тысячи warmups одновременно.
```
