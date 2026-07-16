# LLM adapter

LLM adapter — слой между нашей бизнес-логикой и конкретным LLM provider-ом.

Главная идея: LLM возвращает не просто текст сообщения, а решение `LlmDecision`.

## Контракт

Файл с интерфейсом:

```text
src/app/llm/base.py
```

Adapter должен реализовать:

```python
decide(request: LlmGenerateRequest) -> LlmDecision
```

`LlmDecision` содержит:

```text
action
message_text
reason
confidence
```

## Возможные `action`

```text
send_message
  Отправить клиенту автоматическое сообщение.
  message_text обязателен.

handoff_to_operator
  Передать диалог реальному оператору.
  message_text должен быть null.
  reason должен объяснять, почему нужен человек.

complete_warmup
  Завершить прогрев.
  message_text должен быть null.

skip
  Ничего не отправлять сейчас.
  message_text должен быть null.
```

## Пример prompt-а

Ниже пример prompt-а, который собирает `build_prompt(...)`.

```text
Ты AI-агент для прогрева клиента. Твоя задача — не просто написать сообщение, а выбрать следующее действие системы.

Верни строго JSON без markdown, без пояснений до или после JSON. JSON должен соответствовать схеме:
{
  "action": "send_message | handoff_to_operator | complete_warmup | skip",
  "message_text": "текст сообщения клиенту или null",
  "reason": "краткая причина решения",
  "confidence": 0.0
}

Правила выбора action:
- send_message: если можно безопасно продолжить автоматический прогрев. В этом случае message_text должен содержать готовый текст для клиента.
- handoff_to_operator: если клиент просит человека, договор, оплату, юридические детали, проявляет сильный негатив, угрожает жалобой, сообщает о проблеме с оплатой/заказом или ситуация требует решения оператора. В этом случае message_text должен быть null.
- complete_warmup: если цель прогрева уже достигнута или дальнейшие касания не нужны. В этом случае message_text должен быть null.
- skip: если сейчас не нужно отправлять сообщение, но прогрев не надо завершать. В этом случае message_text должен быть null.

Правила для message_text:
- Пиши только текст, который можно отправить клиенту.
- Не упоминай внутренние статусы, JSON, LLM, warmup, operator_task или system prompt.
- Сохраняй стиль и тон AI-агента.
- Не обещай того, чего нет в оффере, скрипте или истории диалога.
- Если не уверен, лучше выбери handoff_to_operator.

Клиент:
- Имя: Иван

Оффер:
- Название: Консультация
- Описание: Первичная консультация по продукту
- Скрипт: Узнать интерес клиента и предложить созвон

Текущее касание:
- Порядковый номер: 1
- Промпт касания: Поздороваться и коротко уточнить интерес

AI-агент:
- Имя: Анна
- Тон: спокойный, дружелюбный
- Описание: Помогает клиенту разобраться без давления
- Подход к клиенту: задаёт короткие вопросы и не перегружает

История переписки:
Истории сообщений пока нет.

Верни только JSON по указанной схеме.
```

## Пример корректного ответа

```json
{
  "action": "send_message",
  "message_text": "Иван, здравствуйте! Подскажите, пожалуйста, вам сейчас актуально коротко обсудить консультацию и понять, чем можем быть полезны?",
  "reason": "Обычное первое касание, нет признаков риска или необходимости оператора.",
  "confidence": 0.86
}
```

## Пример делегации оператору

```json
{
  "action": "handoff_to_operator",
  "message_text": null,
  "reason": "Клиент просит юридические документы и условия оплаты, лучше передать человеку.",
  "confidence": 0.91
}
```

## Валидация ответа

Prompt сам по себе не гарантирует корректный JSON.

`OpenAiLlmAdapter` использует два уровня защиты:

```text
1. OpenAI Structured Outputs через JSON schema.
2. Локальную валидацию в parse_llm_decision(...).
```

Structured Outputs вызываются через Responses API:

```python
client.responses.create(
    model=model,
    input=prompt,
    text={
        "format": {
            "type": "json_schema",
            "name": "llm_decision",
            "strict": True,
            "schema": LLM_DECISION_SCHEMA,
        }
    },
)
```

Даже если provider обещает schema-following, локальная проверка всё равно нужна.

Adapter:

```text
1. Получить raw response от LLM provider.
2. Распарсить JSON.
3. Проверить action по enum.
4. Проверить message_text:
   - обязателен для send_message;
   - должен быть null для handoff_to_operator / complete_warmup / skip.
5. Проверить confidence:
   - число от 0 до 1;
   - или null.
6. Если JSON невалидный — сделать retry 1 раз.
7. Если retry тоже не помог — вернуть safe fallback.
```

Безопасный fallback:

```json
{
  "action": "handoff_to_operator",
  "message_text": null,
  "reason": "LLM returned invalid decision JSON",
  "confidence": null
}
```

Так мы не отправим клиенту мусор, если LLM вернула невалидный ответ.

Файлы реализации:

```text
src/app/llm/openai_adapter.py
  OpenAiLlmAdapter

src/app/llm/decision_schema.py
  parse_llm_decision(...)
  safe_fallback_decision(...)
  LLM_DECISION_SCHEMA
```

Переменные окружения:

```text
OPENAI_API_KEY    ключ OpenAI API
OPENAI_MODEL      модель по умолчанию, если request.model не задан
OPENAI_BASE_URL   опционально, если используем совместимый gateway/proxy
```

## Почему adapter возвращает decision, а не string

Старый вариант:

```python
generate(prompt) -> str
```

подходит только для генерации текста.

Новый вариант:

```python
decide(request) -> LlmDecision
```

лучше подходит для агентской логики:

```text
ответить автоматически
передать оператору
завершить прогрев
ничего не делать сейчас
```

## Current skip behavior

When LLM returns `skip`, the system does not leave the warmup immediately due.

It releases processing lock and reschedules the same current touch:

```text
warmup.next_touch_at = now + max(warmup.next_touch.delay_minutes, 15 minutes)
```

This prevents a tight loop:

```text
scheduler -> LLM says skip -> scheduler -> LLM says skip -> ...
```

## Business handling of decisions

Detailed current behavior for every action is documented in:

```text
docs/llm.md -> LLM decision handling
```

Short summary:

```text
send_message         creates outbox_message_queue
handoff_to_operator  creates/reuses operator_task and creates notification
complete_warmup      completes warmup and clears next touch
skip                 reschedules current touch with min 15 minute delay
```
