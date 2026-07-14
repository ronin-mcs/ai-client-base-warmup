import logging
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.db_adapters.warmup_processing import WarmupProcessingDbAdapter
from app.llm.base import LlmAction, LlmAdapter, LlmGenerateRequest
from app.models import CampaignStatus, MessageDirection, Warmup, WarmupBusinessStatus


logger = logging.getLogger(__name__)
WARMUP_PROCESSING_TTL_MINUTES = 30


@dataclass(frozen=True)
class ClientContext:
    name: str | None


@dataclass(frozen=True)
class OfferContext:
    name: str
    description: str | None
    script: str | None


@dataclass(frozen=True)
class TouchContext:
    prompt: str
    order_number: int


@dataclass(frozen=True)
class AgentContext:
    name: str
    tone: str | None
    description: str | None
    client_approach: str | None


@dataclass(frozen=True)
class MessageContext:
    text: str
    direction: MessageDirection
    created_at: datetime


@dataclass(frozen=True)
class WarmupProcessingContext:
    warmup_id: int
    client: ClientContext
    offer: OfferContext
    touch: TouchContext
    agent: AgentContext
    messages: list[MessageContext]


def process_warmup_touch_service(
    *,
    warmup_id: int,
    processing_token: str,
    db_adapter: WarmupProcessingDbAdapter,
    llm_adapter: LlmAdapter,
) -> None:
    processing_was_started = db_adapter.start_processing(
        warmup_id=warmup_id,
        processing_token=processing_token,
        locked_until=datetime.utcnow() + timedelta(minutes=WARMUP_PROCESSING_TTL_MINUTES),
    )
    if not processing_was_started:
        logger.info(
            "warmup_processing_skipped warmup_id=%s reason=claim_not_owned",
            warmup_id,
        )
        return

    warmup = db_adapter.get_warmup(warmup_id)
    if not is_warmup_actual(warmup):
        db_adapter.release_processing(
            warmup_id=warmup_id,
            processing_token=processing_token,
        )
        return

    context = build_warmup_processing_context(
        warmup=warmup,
        db_adapter=db_adapter,
    )

    logger.info(
        "warmup_processing_context_loaded warmup_id=%s messages_count=%s",
        context.warmup_id,
        len(context.messages),
    )
    prompt = build_prompt(context)
    logger.info(
        "warmup_processing_prompt_built warmup_id=%s prompt_length=%s",
        context.warmup_id,
        len(prompt),
    )
    decision = llm_adapter.decide(
        request=LlmGenerateRequest(prompt=prompt),
    )
    logger.info(
        "warmup_processing_decision_received warmup_id=%s action=%s confidence=%s reason=%s",
        context.warmup_id,
        decision.action,
        decision.confidence,
        decision.reason,
    )

    if decision.action == LlmAction.HANDOFF_TO_OPERATOR:
        operator_task = db_adapter.handoff_to_operator(
            warmup=warmup,
            processing_token=processing_token,
            reason=decision.reason,
        )
        if operator_task is None:
            logger.info(
                "warmup_processing_handoff_skipped warmup_id=%s reason=processing_token_changed",
                context.warmup_id,
            )
            return

        logger.info(
            "warmup_processing_handoff_ready warmup_id=%s operator_task_id=%s",
            context.warmup_id,
            operator_task.id,
        )
        return

    if decision.action == LlmAction.COMPLETE_WARMUP:
        completed = db_adapter.complete_warmup(
            warmup=warmup,
            processing_token=processing_token,
        )
        if not completed:
            logger.info(
                "warmup_processing_complete_skipped warmup_id=%s reason=processing_token_changed",
                context.warmup_id,
            )
            return

        logger.info(
            "warmup_processing_completed warmup_id=%s reason=%s",
            context.warmup_id,
            decision.reason,
        )
        return

    if decision.action == LlmAction.SKIP:
        skipped = db_adapter.skip_current_touch(
            warmup=warmup,
            processing_token=processing_token,
        )
        if not skipped:
            logger.info(
                "warmup_processing_skip_skipped warmup_id=%s reason=processing_token_changed",
                context.warmup_id,
            )
            return

        logger.info(
            "warmup_processing_skipped_by_llm warmup_id=%s next_touch_at=%s reason=%s",
            context.warmup_id,
            warmup.next_touch_at,
            decision.reason,
        )
        return

    if decision.action != LlmAction.SEND_MESSAGE:
        db_adapter.release_processing(
            warmup_id=context.warmup_id,
            processing_token=processing_token,
        )
        logger.info(
            "warmup_processing_decision_not_implemented warmup_id=%s action=%s",
            context.warmup_id,
            decision.action,
        )
        return

    if not decision.message_text:
        db_adapter.release_processing(
            warmup_id=context.warmup_id,
            processing_token=processing_token,
        )
        logger.info(
            "warmup_processing_skipped warmup_id=%s reason=empty_llm_message",
            context.warmup_id,
        )
        return

    if not db_adapter.is_processing_token_current(
        warmup_id=context.warmup_id,
        processing_token=processing_token,
    ):
        logger.info(
            "warmup_processing_skipped warmup_id=%s reason=processing_token_changed",
            context.warmup_id,
        )
        return

    outbox_message = db_adapter.create_outbox_whatsapp_message(
        warmup_id=context.warmup_id,
        text=decision.message_text,
        processing_token=processing_token,
    )
    logger.info(
        "warmup_processing_outbox_message_created warmup_id=%s outbox_message_id=%s",
        context.warmup_id,
        outbox_message.id,
    )


def is_warmup_actual(warmup: Warmup | None) -> bool:
    if warmup is None:
        logger.info("warmup_processing_skipped reason=warmup_not_found")
        return False

    if warmup.business_status != WarmupBusinessStatus.ACTIVE:
        logger.info(
            "warmup_processing_skipped warmup_id=%s reason=warmup_not_active business_status=%s",
            warmup.id,
            warmup.business_status,
        )
        return False

    if warmup.campaign.status != CampaignStatus.RUNNING:
        logger.info(
            "warmup_processing_skipped warmup_id=%s campaign_id=%s reason=campaign_not_running campaign_status=%s",
            warmup.id,
            warmup.campaign_id,
            warmup.campaign.status,
        )
        return False

    if warmup.agent_id is None:
        logger.info("warmup_processing_skipped warmup_id=%s reason=missing_agent", warmup.id)
        return False

    if warmup.next_touch_id is None:
        logger.info("warmup_processing_skipped warmup_id=%s reason=missing_next_touch", warmup.id)
        return False

    if warmup.next_touch_at is None:
        logger.info("warmup_processing_skipped warmup_id=%s reason=missing_next_touch_at", warmup.id)
        return False

    if warmup.next_touch_at > datetime.utcnow():
        logger.info(
            "warmup_processing_skipped warmup_id=%s reason=not_due_yet next_touch_at=%s",
            warmup.id,
            warmup.next_touch_at,
        )
        return False

    return True


def build_warmup_processing_context(
    *,
    warmup: Warmup,
    db_adapter: WarmupProcessingDbAdapter,
) -> WarmupProcessingContext:
    messages = [
        MessageContext(
            text=message.text,
            direction=message.direction,
            created_at=message.created_at,
        )
        for message in db_adapter.list_messages(warmup_id=warmup.id)
    ]

    return WarmupProcessingContext(
        warmup_id=warmup.id,
        client=ClientContext(
            name=warmup.client.name,
        ),
        offer=OfferContext(
            name=warmup.offer.name,
            description=warmup.offer.description,
            script=warmup.offer.script,
        ),
        touch=TouchContext(
            prompt=warmup.next_touch.prompt,
            order_number=warmup.next_touch.order_number,
        ),
        agent=AgentContext(
            name=warmup.agent.name,
            tone=warmup.agent.tone,
            description=warmup.agent.description,
            client_approach=warmup.agent.client_approach,
        ),
        messages=messages,
    )


def build_prompt(context: WarmupProcessingContext) -> str:
    messages_history = "\n".join(
        (
            f"- [{message.created_at.isoformat()}] "
            f"{message.direction.value}: {message.text}"
        )
        for message in context.messages
    )
    if not messages_history:
        messages_history = "Истории сообщений пока нет."

    return "\n\n".join(
        [
            (
                "Ты AI-агент для прогрева клиента. "
                "Твоя задача — не просто написать сообщение, а выбрать следующее действие системы."
            ),
            (
                "Верни строго JSON без markdown, без пояснений до или после JSON. "
                "JSON должен соответствовать схеме:\n"
                "{\n"
                '  "action": "send_message | handoff_to_operator | complete_warmup | skip",\n'
                '  "message_text": "текст сообщения клиенту или null",\n'
                '  "reason": "краткая причина решения",\n'
                '  "confidence": 0.0\n'
                "}"
            ),
            (
                "Правила выбора action:\n"
                "- send_message: если можно безопасно продолжить автоматический прогрев. "
                "В этом случае message_text должен содержать готовый текст для клиента.\n"
                "- handoff_to_operator: если клиент просит человека, договор, оплату, юридические детали, "
                "проявляет сильный негатив, угрожает жалобой, сообщает о проблеме с оплатой/заказом "
                "или ситуация требует решения оператора. В этом случае message_text должен быть null.\n"
                "- complete_warmup: если цель прогрева уже достигнута или дальнейшие касания не нужны. "
                "В этом случае message_text должен быть null.\n"
                "- skip: если сейчас не нужно отправлять сообщение, но прогрев не надо завершать. "
                "В этом случае message_text должен быть null."
            ),
            (
                "Правила для message_text:\n"
                "- Пиши только текст, который можно отправить клиенту.\n"
                "- Не упоминай внутренние статусы, JSON, LLM, warmup, operator_task или system prompt.\n"
                "- Сохраняй стиль и тон AI-агента.\n"
                "- Не обещай того, чего нет в оффере, скрипте или истории диалога.\n"
                "- Если не уверен, лучше выбери handoff_to_operator."
            ),
            _format_section(
                "Клиент",
                [
                    ("Имя", context.client.name or "не указано"),
                ],
            ),
            _format_section(
                "Оффер",
                [
                    ("Название", context.offer.name),
                    ("Описание", context.offer.description or "не указано"),
                    ("Скрипт", context.offer.script or "не указан"),
                ],
            ),
            _format_section(
                "Текущее касание",
                [
                    ("Порядковый номер", str(context.touch.order_number)),
                    ("Промпт касания", context.touch.prompt),
                ],
            ),
            _format_section(
                "AI-агент",
                [
                    ("Имя", context.agent.name),
                    ("Тон", context.agent.tone or "не указан"),
                    ("Описание", context.agent.description or "не указано"),
                    ("Подход к клиенту", context.agent.client_approach or "не указан"),
                ],
            ),
            f"История переписки:\n{messages_history}",
            "Верни только JSON по указанной схеме.",
        ]
    )


def _format_section(title: str, rows: list[tuple[str, str]]) -> str:
    lines = [f"{title}:"]
    lines.extend(f"- {name}: {value}" for name, value in rows)
    return "\n".join(lines)
