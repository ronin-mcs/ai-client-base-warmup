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
