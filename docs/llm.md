# LLM adapter

LLM layer больше не должен восприниматься как простой генератор текста.

Он принимает контекст прогрева и возвращает решение:

```text
что системе делать дальше?
```

## Интерфейс

Файл:

```text
src/app/llm/base.py
```

Основные структуры:

```text
LlmGenerateRequest
  prompt
  model
  temperature
  max_output_tokens

LlmDecision
  action
  message_text
  reason
  confidence
```

Метод adapter-а:

```python
decide(request: LlmGenerateRequest) -> LlmDecision
```

## Конфигурация LLM в БД

Для управления LLM используем две таблицы:

```text
llm_providers
llm_models
```

Коротко:

```text
llm_providers — где лежит мозг
llm_models    — какой именно мозг и как его просить думать
```

### llm_providers

`llm_providers` хранит внешний сервис, куда мы ходим за генерацией/решением.

Примеры:

```text
OpenAI Main
Anthropic Backup
OpenRouter Test
Local Ollama
```

Колонки:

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

Роль:

```text
name
  Название provider-а для человека.

provider
  Тип provider-а. По нему backend поймёт, какой adapter использовать.

base_url
  Адрес API. Для обычного OpenAI можно оставить null.

api_key_env_name
  Имя env-переменной с API key.
  Сам секретный ключ в БД не храним.

is_active
  Позволяет выключить provider без удаления.
```

Пример:

```text
id | name        | provider | base_url | api_key_env_name | is_active
1  | OpenAI Main | openai   | null     | OPENAI_API_KEY   | true
```

### llm_models

`llm_models` хранит конкретную модель и её настройки.

Provider — это "куда ходим". Model — это "какую модель и с какими параметрами используем".

Колонки:

```text
id                 primary key
provider_id        foreign key -> llm_providers.id, index
name               string, index
model              string, index
is_default         boolean, index
temperature        float, nullable
max_output_tokens  integer, nullable
config_json        text, nullable
created_at         datetime
updated_at         datetime
```

Роль:

```text
provider_id
  Связь с provider-ом.

name
  Человеческое название настройки, например GPT Warmup Fast.

model
  Реальное имя модели у provider-а.

is_default
  Модель по умолчанию, если offer/campaign/agent не указали другую.

temperature
  Насколько ответ будет вариативным.
  Для прогрева обычно ставим 0.2-0.7.

max_output_tokens
  Лимит длины ответа.

config_json
  Запасное поле для редких provider-specific настроек.
```

Пример:

```text
id | provider_id | name            | model        | is_default | temperature | max_output_tokens
1  | 1           | GPT Warmup Main | gpt-4.1-mini | true       | 0.4         | 500
```

Связь:

```text
llm_providers 1 -> many llm_models
```

Пример:

```text
OpenAI Main
  -> GPT Warmup Fast
  -> GPT Warmup Quality
  -> GPT Cheap Test
```

## Как AI worker будет выбирать модель

Плановый поток:

```text
AI Worker
-> берёт warmup
-> собирает prompt
-> ищет default llm_model
-> по llm_model.provider_ref.provider выбирает adapter
-> вызывает adapter.decide(...)
-> получает LlmDecision
-> выполняет send_message / handoff / complete / skip
```

Worker не должен напрямую знать:

```text
какой provider используется
какой base_url
какая env-переменная содержит API key
какое имя модели у provider-а
```

Он должен работать через service/factory:

```text
дай активную модель по умолчанию
создай adapter под её provider
получи LlmDecision
```

Current implementation files:

```text
src/app/db_adapters/llm.py
  Reads active default llm_model with its llm_provider from DB.

src/app/llm/factory.py
  Creates concrete LlmAdapter by provider type.

src/app/llm/openai_adapter.py
  OpenAI implementation. Can receive model/base_url/api_key/temperature/max_output_tokens from DB config.

src/app/tasks/warmups.py
  AI Celery task. Reads default LLM config from DB before calling warmup_processing.
```

Current fallback:

```text
If DB does not contain active default llm_model yet,
AI worker creates OpenAiLlmAdapter from env:
OPENAI_API_KEY
OPENAI_BASE_URL
OPENAI_MODEL
```

## Startup seed

At startup `create_tables()` also calls `seed_default_llm_config()`.

It creates default records only if they do not exist yet:

```text
llm_providers
  name = OpenAI Main
  provider = openai
  base_url = OPENAI_BASE_URL or null
  api_key_env_name = OPENAI_API_KEY
  is_active = true

llm_models
  provider_id = OpenAI Main
  name = GPT Warmup Main
  model = OPENAI_MODEL or gpt-4.1-mini
  is_default = true if there is no other active default model
  temperature = 0.4
  max_output_tokens = 500
```

The seed does not overwrite existing superadmin settings.

## `LlmAction`

```text
send_message
  LLM решила отправить клиенту сообщение.
  message_text должен быть заполнен.
  Система создаёт outbox_message_queue.

handoff_to_operator
  LLM решила, что нужен реальный оператор.
  message_text обычно пустой.
  reason должен объяснять, почему нужен человек.
  Позже система должна поставить warmup.business_status = needs_operator
  и создать operator_task.

complete_warmup
  LLM решила, что прогрев можно завершить.
  Позже система должна поставить warmup.business_status = completed.

skip
  LLM решила ничего не отправлять сейчас.
  Система освобождает processing lock и не создаёт outbox.
```

## Почему не `generate() -> str`

Раньше интерфейс был:

```python
generate(prompt) -> str
```

Этого мало, потому что агент должен уметь не только писать текст, но и принимать решение:

```text
ответить автоматически
передать оператору
завершить прогрев
пропустить шаг
```

Поэтому новый интерфейс:

```python
decide(...) -> LlmDecision
```

## Текущее состояние реализации

Сейчас в `warmup_processing` реализован только путь:

```text
action = send_message
```

Он создаёт outbox message.

Остальные action пока логируются и освобождают processing lock.
Следующий шаг — реализовать `handoff_to_operator` через:

```text
warmup.business_status = needs_operator
operator_tasks.status = open
notification
```

## Current implementation note

Implemented actions:

```text
send_message
  Creates outbox_message_queue.

handoff_to_operator
  Sets warmup.business_status = needs_operator.
  Releases processing lock.
  Creates operator_tasks(status = open, reason = LLM reason).

complete_warmup
  Sets warmup.business_status = completed.
  Releases processing lock.
  Clears next_touch_id and next_touch_at.

skip
  Releases processing lock.
  Reschedules current touch: next_touch_at = now + max(current touch.delay_minutes, 15 minutes).
```

## LLM decision handling

This is the current source of truth for how `warmup_processing` handles every `LlmDecision.action`.

Common rule before any action:

```text
The task must own current warmup.processing_token.
If token changed, the action is skipped.
```

### send_message

LLM response shape:

```json
{
  "action": "send_message",
  "message_text": "Text that can be sent to the client",
  "reason": "Why this message is safe/useful now",
  "confidence": 0.86
}
```

System behavior:

```text
1. Validate that message_text is not empty.
2. Check processing_token is still current.
3. Create outbox_message_queue(status = pending).
4. Store warmup_id, text and processing_token in outbox payload.
5. Do not send WhatsApp message directly from AI worker.
```

What happens next:

```text
Outbox Worker picks pending outbox message.
Message Sender task sends it through messenger adapter.
After successful send, warmup advances to the next touch or becomes completed.
```

### handoff_to_operator

LLM response shape:

```json
{
  "action": "handoff_to_operator",
  "message_text": null,
  "reason": "Client asks for payment/legal/human help",
  "confidence": 0.91
}
```

System behavior in one DB transaction:

```text
1. Check whether the same warmup already has active operator_task:
   status in (open, in_progress)
2. If active task exists:
   - do not create duplicate operator_task
   - do not create duplicate notification
   - release processing lock
   - return existing operator_task
3. If active task does not exist:
   - warmup.business_status = needs_operator
   - warmup.processing_status = idle
   - warmup.processing_token = null
   - warmup.locked_until = null
   - create operator_tasks(status = open, reason = LLM reason)
   - create notifications(type = operator_task_created, status = unread)
```

Important result:

```text
Scheduler no longer picks this warmup because scheduler works only with business_status = active.
```

### complete_warmup

LLM response shape:

```json
{
  "action": "complete_warmup",
  "message_text": null,
  "reason": "Goal reached or further touches are not needed",
  "confidence": 0.88
}
```

System behavior:

```text
1. warmup.business_status = completed
2. warmup.processing_status = idle
3. warmup.processing_token = null
4. warmup.locked_until = null
5. warmup.next_touch_id = null
6. warmup.next_touch_at = null
```

Important result:

```text
Scheduler no longer picks this warmup.
No outgoing message is created.
No operator_task is created.
```

### skip

LLM response shape:

```json
{
  "action": "skip",
  "message_text": null,
  "reason": "Not enough context to send anything right now",
  "confidence": 0.74
}
```

System behavior:

```text
1. Release processing lock.
2. Keep warmup.business_status = active.
3. Keep the same current next_touch_id.
4. Reschedule current touch:
   warmup.next_touch_at = now + max(current touch.delay_minutes, 15 minutes)
```

Why we reschedule:

```text
Without rescheduling, scheduler could immediately pick the same warmup again,
causing a loop: scheduler -> LLM says skip -> scheduler -> LLM says skip.
```

### confidence

`confidence` is currently validated and logged, but it does not change business behavior yet.

Validation:

```text
confidence can be null or a number from 0 to 1.
```

Possible future rule:

```text
if action = send_message and confidence < threshold:
  use handoff_to_operator or skip instead
```
