# Categories

POST /api/v1/categories
    - создаёт категорию

DELETE /api/v1/categories/{category_id}
    - удаляет категорию

==================================================================================

# Offers

POST /api/v1/categories/{category_id}/offers
    - создаёт оффер внутри категории

DELETE /api/v1/offers/{offer_id}
    - удаляет оффер внутри категории

PATCH /api/v1/offers/{offer_id}
{
  "name": "Новое название",
  "description": "Новое описание"
}

## POST /api/v1/offers/{offer_id}/clients
    - добавляет номера телефонов в оффер
    - создаёт campaign или использует переданный campaign_id
    - привязывает warmups к campaign_id
    - если campaign_id не передан и такая же база уже загружалась, вернёт 409 Conflict
    - чтобы всё равно создать новую campaign с такой же базой, передай force_new_campaign=true
    - campaign_id можно передать только для campaign со статусом draft/paused/stopped
    - если campaign running/completed, вернёт 409 Conflict
    - поддерживает application/json:
      { "campaign_id": 1, "force_new_campaign": false, "phone_numbers": ["87001234567", "+7 701 234 56 78"] }
    - поддерживает multipart/form-data:
      file=<clients.csv>
      campaign_id=1
      force_new_campaign=false

==================================================================================






# Scripts

GET /api/v1/offers/{offer_id}/script
    - возвращает скрипт для оффера

PUT /api/v1/offers/{offer_id}/script
    - creates new active script version
    - body: { "script": "Текст скрипта" }
    - обновляет скрипт для оффера

## Versions of script

GET /api/v1/offers/{offer_id}/script/versions
    - list script versions

GET /api/v1/offers/{offer_id}/script/versions/{version}
    - get script version

POST /api/v1/offers/{offer_id}/script/versions/{version}/activate
    - activate script version and update offers.script

# Touch sequence

GET /api/v1/offers/{offer_id}/touch-sequence
    - возвращает цепочку касаний оффера

PUT /api/v1/offers/{offer_id}/touch-sequence
    - полностью заменяет цепочку касаний оффера
    - body:
      {
        "steps": [
          { "order_number": 1, "prompt": "Первое касание", "delay_minutes": 0 }
        ]
      }


# Agents 

POST   /api/v1/agents
    - создаёт AI-агента
    - body:
      {
        "name": "Анна",
        "tone": "дружелюбный",
        "description": "Помогает прогревать клиентов",
        "client_approach": "Мягко задаёт вопросы и ведёт к офферу"
      }

GET    /api/v1/agents
    - возвращает список агентов

GET    /api/v1/agents/{agent_id}
    - возвращает одного агента

PATCH  /api/v1/agents/{agent_id}
    - частично обновляет агента
    - body:
      {
        "tone": "спокойный",
        "description": null
      }

DELETE /api/v1/agents/{agent_id}
    - удаляет агента
    - если агент уже используется в warmups, вернёт 409 Conflict


# Campaigns

POST   /api/v1/campaigns
GET    /api/v1/campaigns
GET    /api/v1/campaigns/{campaign_id}
PATCH  /api/v1/campaigns/{campaign_id}

POST /api/v1/campaigns/{campaign_id}/start
    - переводит campaign в running
    - разрешено из draft/paused/stopped
    - если started_at пустой, ставит текущее время

POST /api/v1/campaigns/{campaign_id}/pause
    - переводит campaign из running в paused

POST /api/v1/campaigns/{campaign_id}/resume
    - переводит campaign из paused/stopped в running
    - если started_at пустой, ставит текущее время

POST /api/v1/campaigns/{campaign_id}/stop
    - переводит campaign из draft/running/paused в stopped
    - ставит stopped_at

# Background jobs / cancellation

POST /api/v1/jobs/{job_id}/cancel
    - отменяет долгую фоновую задачу через status в БД.
    - Jobs Worker должен периодически проверять status и аккуратно останавливать обработку.

GET /api/v1/jobs/{job_id}
    - возвращает статус фоновой задачи.

# Jobs Worker

Default:
    python -m app.workers.jobs_worker
    - polling по таблице jobs

RabbitMQ:
    JOBS_BROKER=rabbitmq python -m app.workers.jobs_worker --transport rabbitmq
    - API публикует { "job_id": ... } в очередь RabbitMQ
    - worker получает job_id из очереди
    - сама job и её status всё равно хранятся в таблице jobs




#

POST /webhooks/whatsapp/{account_id}
GET  /webhooks/whatsapp/{account_id}   // верификация webhook
