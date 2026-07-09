import logging
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.db_adapters.warmup_processing import WarmupProcessingDbAdapter
from app.llm.base import LlmAdapter
from app.models import CampaignStatus, MessageDirection, Warmup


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
    generated_message = llm_adapter.generate(prompt=prompt)
    logger.info(
        "warmup_processing_message_generated warmup_id=%s message_length=%s",
        context.warmup_id,
        len(generated_message),
    )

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
        text=generated_message,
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

    if warmup.is_completed:
        logger.info(
            "warmup_processing_skipped warmup_id=%s reason=warmup_completed",
            warmup.id,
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
            "Ты AI-агент для прогрева клиента. Сгенерируй следующее сообщение клиенту.",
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
            (
                "Ответь только текстом сообщения для клиента. "
                "Не добавляй технические комментарии, JSON или объяснения."
            ),
        ]
    )


def _format_section(title: str, rows: list[tuple[str, str]]) -> str:
    lines = [f"{title}:"]
    lines.extend(f"- {name}: {value}" for name, value in rows)
    return "\n".join(lines)
