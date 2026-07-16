from datetime import datetime
from enum import StrEnum

from sqlalchemy import Boolean, DateTime, Enum, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class MessageDirection(StrEnum):
    INCOMING = "incoming"
    OUTGOING = "outgoing"


class JobStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class JobType(StrEnum):
    CLIENT_CSV_IMPORT = "client_csv_import"


class OutboxMessageType(StrEnum):
    WHATSAPP_MESSAGE = "whatsapp_message"


class OutboxMessageStatus(StrEnum):
    PENDING = "pending"
    SENDING = "sending"
    SENT = "sent"
    FAILED = "failed"


class CampaignStatus(StrEnum):
    DRAFT = "draft"
    RUNNING = "running"
    PAUSED = "paused"
    STOPPED = "stopped"
    COMPLETED = "completed"


class NotificationStatus(StrEnum):
    UNREAD = "unread"
    READ = "read"


class NotificationType(StrEnum):
    CAMPAIGN_COMPLETED = "campaign_completed"
    OPERATOR_TASK_CREATED = "operator_task_created"


class WarmupProcessingStatus(StrEnum):
    IDLE = "idle"
    QUEUED = "queued"
    PROCESSING = "processing"


class WarmupBusinessStatus(StrEnum):
    ACTIVE = "active"
    NEEDS_OPERATOR = "needs_operator"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class OperatorTaskStatus(StrEnum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"
    CANCELLED = "cancelled"


class OperatorTaskResolution(StrEnum):
    CONTINUE_WARMUP = "continue_warmup"
    COMPLETE_WARMUP = "complete_warmup"
    CANCEL_WARMUP = "cancel_warmup"
    MANUAL_MESSAGE_SENT = "manual_message_sent"


class MessengerChannelType(StrEnum):
    WHATSAPP = "whatsapp"
    TELEGRAM = "telegram"
    INSTAGRAM = "instagram"


class MessengerProviderKind(StrEnum):
    OPENWA = "openwa"
    TELEGRAM_BOT_API = "telegram_bot_api"
    INSTAGRAM_GRAPH = "instagram_graph"


class MessengerChannelStatus(StrEnum):
    CREATED = "created"
    CONNECTING = "connecting"
    READY = "ready"
    DISCONNECTED = "disconnected"
    FAILED = "failed"


class LlmProviderKind(StrEnum):
    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    OPENROUTER = "openrouter"
    LOCAL = "local"


class Category(Base):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255), unique=True, index=True)

    offers: Mapped[list["Offer"]] = relationship(back_populates="category")


class Offer(Base):
    __tablename__ = "offers"
    __table_args__ = (
        UniqueConstraint("category_id", "name", name="uq_offers_category_name"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"), index=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    description: Mapped[str | None] = mapped_column(Text)
    script: Mapped[str | None] = mapped_column(Text)
    active_script_version_id: Mapped[int | None] = mapped_column(Integer, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    category: Mapped["Category"] = relationship(back_populates="offers")
    script_versions: Mapped[list["OfferScriptVersion"]] = relationship(back_populates="offer", cascade="all, delete-orphan")
    touches: Mapped[list["Touch"]] = relationship(back_populates="offer", cascade="all, delete-orphan")
    warmups: Mapped[list["Warmup"]] = relationship(back_populates="offer")
    campaigns: Mapped[list["Campaign"]] = relationship(back_populates="offer")


class OfferScriptVersion(Base):
    __tablename__ = "offer_script_versions"
    __table_args__ = (
        UniqueConstraint("offer_id", "version", name="uq_offer_script_versions_offer_version"),
        Index("ix_offer_script_versions_offer_active", "offer_id", "is_active"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    offer_id: Mapped[int] = mapped_column(ForeignKey("offers.id"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    script: Mapped[str] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    offer: Mapped["Offer"] = relationship(back_populates="script_versions")


class Touch(Base):
    __tablename__ = "touches"
    __table_args__ = (
        UniqueConstraint("offer_id", "order_number", name="uq_touches_offer_order"),
        Index("ix_touches_offer_order", "offer_id", "order_number"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    offer_id: Mapped[int] = mapped_column(ForeignKey("offers.id"), index=True)
    prompt: Mapped[str] = mapped_column(Text)
    order_number: Mapped[int] = mapped_column(Integer)
    delay_minutes: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    offer: Mapped["Offer"] = relationship(back_populates="touches")
    warmups: Mapped[list["Warmup"]] = relationship(back_populates="next_touch")


class Agent(Base):
    __tablename__ = "agents"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    tone: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    client_approach: Mapped[str | None] = mapped_column(Text)

    warmups: Mapped[list["Warmup"]] = relationship(back_populates="agent")


class Campaign(Base):
    __tablename__ = "campaigns"
    __table_args__ = (
        Index("ix_campaigns_status_created", "status", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    offer_id: Mapped[int] = mapped_column(ForeignKey("offers.id"), index=True)
    status: Mapped[CampaignStatus] = mapped_column(
        Enum(CampaignStatus),
        default=CampaignStatus.DRAFT,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime)

    offer: Mapped["Offer"] = relationship(back_populates="campaigns")
    warmups: Mapped[list["Warmup"]] = relationship(back_populates="campaign")
    operator_tasks: Mapped[list["OperatorTask"]] = relationship(back_populates="campaign")


class MessengerProvider(Base):
    __tablename__ = "messenger_providers"
    __table_args__ = (
        UniqueConstraint("name", name="uq_messenger_providers_name"),
        Index("ix_messenger_providers_active_type", "is_active", "channel_type"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    channel_type: Mapped[MessengerChannelType] = mapped_column(Enum(MessengerChannelType), index=True)
    provider: Mapped[MessengerProviderKind] = mapped_column(Enum(MessengerProviderKind), index=True)
    base_url: Mapped[str] = mapped_column(String(2048))
    api_key_env_name: Mapped[str | None] = mapped_column(String(255))
    max_sessions: Mapped[int] = mapped_column(Integer, default=10)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    config_json: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    channels: Mapped[list["MessengerChannel"]] = relationship(back_populates="provider_ref")


class MessengerChannel(Base):
    __tablename__ = "messenger_channels"
    __table_args__ = (
        UniqueConstraint(
            "provider_id",
            "provider_channel_id",
            name="uq_messenger_channels_provider_channel",
        ),
        Index("ix_messenger_channels_provider_status", "provider_id", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    provider_id: Mapped[int] = mapped_column(ForeignKey("messenger_providers.id"), index=True)
    channel_type: Mapped[MessengerChannelType] = mapped_column(Enum(MessengerChannelType), index=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    status: Mapped[MessengerChannelStatus] = mapped_column(
        Enum(MessengerChannelStatus),
        default=MessengerChannelStatus.CREATED,
        index=True,
    )
    provider_channel_id: Mapped[str | None] = mapped_column(String(255), index=True)
    external_phone: Mapped[str | None] = mapped_column(String(64), index=True)
    display_name: Mapped[str | None] = mapped_column(String(255))
    config_json: Mapped[str | None] = mapped_column(Text)
    connected_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_active_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    provider_ref: Mapped["MessengerProvider"] = relationship(back_populates="channels")


class LlmProvider(Base):
    __tablename__ = "llm_providers"
    __table_args__ = (
        UniqueConstraint("name", name="uq_llm_providers_name"),
        Index("ix_llm_providers_active_provider", "is_active", "provider"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    provider: Mapped[LlmProviderKind] = mapped_column(Enum(LlmProviderKind), index=True)
    base_url: Mapped[str | None] = mapped_column(String(2048))
    api_key_env_name: Mapped[str | None] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    models: Mapped[list["LlmModel"]] = relationship(back_populates="provider_ref")


class LlmModel(Base):
    __tablename__ = "llm_models"
    __table_args__ = (
        UniqueConstraint("provider_id", "name", name="uq_llm_models_provider_name"),
        Index("ix_llm_models_provider_default", "provider_id", "is_default"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    provider_id: Mapped[int] = mapped_column(ForeignKey("llm_providers.id"), index=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    model: Mapped[str] = mapped_column(String(255), index=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    temperature: Mapped[float | None] = mapped_column(Float)
    max_output_tokens: Mapped[int | None] = mapped_column(Integer)
    config_json: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    provider_ref: Mapped["LlmProvider"] = relationship(back_populates="models")


class Client(Base):
    __tablename__ = "clients"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str | None] = mapped_column(String(255))
    phone_encrypted: Mapped[str] = mapped_column(Text)
    phone_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    phone_region: Mapped[str | None] = mapped_column(String(8))
    phone_timezone: Mapped[str | None] = mapped_column(String(255))
    chat_id: Mapped[str | None] = mapped_column(String(255), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    warmups: Mapped[list["Warmup"]] = relationship(back_populates="client")
    messages: Mapped[list["Message"]] = relationship(back_populates="client")
    operator_tasks: Mapped[list["OperatorTask"]] = relationship(back_populates="client")


class Warmup(Base):
    __tablename__ = "warmups"
    __table_args__ = (
        UniqueConstraint("client_id", "campaign_id", name="uq_warmups_client_campaign"),
        Index("ix_warmups_due", "business_status", "next_touch_at"),
        Index("ix_warmups_campaign_due", "campaign_id", "business_status", "next_touch_at"),
        Index(
            "ix_warmups_scheduler_claim",
            "campaign_id",
            "business_status",
            "processing_status",
            "next_touch_at",
            "locked_until",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"), index=True)
    offer_id: Mapped[int] = mapped_column(ForeignKey("offers.id"), index=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id"), index=True)
    agent_id: Mapped[int | None] = mapped_column(ForeignKey("agents.id"), index=True)
    next_touch_order: Mapped[int] = mapped_column(Integer, default=1)
    next_touch_id: Mapped[int | None] = mapped_column(ForeignKey("touches.id"), index=True)
    next_touch_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    business_status: Mapped[WarmupBusinessStatus] = mapped_column(
        Enum(WarmupBusinessStatus),
        default=WarmupBusinessStatus.ACTIVE,
        index=True,
    )
    processing_status: Mapped[WarmupProcessingStatus] = mapped_column(
        Enum(WarmupProcessingStatus),
        default=WarmupProcessingStatus.IDLE,
        index=True,
    )
    processing_token: Mapped[str | None] = mapped_column(String(36), index=True)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    processing_attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text)
    last_error_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_updated: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    client: Mapped["Client"] = relationship(back_populates="warmups")
    offer: Mapped["Offer"] = relationship(back_populates="warmups")
    campaign: Mapped["Campaign"] = relationship(back_populates="warmups")
    agent: Mapped["Agent | None"] = relationship(back_populates="warmups")
    next_touch: Mapped["Touch | None"] = relationship(back_populates="warmups")
    messages: Mapped[list["Message"]] = relationship(back_populates="warmup")
    operator_tasks: Mapped[list["OperatorTask"]] = relationship(back_populates="warmup")


class OperatorTask(Base):
    __tablename__ = "operator_tasks"
    __table_args__ = (
        Index("ix_operator_tasks_status_created", "status", "created_at"),
        Index("ix_operator_tasks_assigned_status", "assigned_to", "status"),
        Index("ix_operator_tasks_warmup_status", "warmup_id", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    warmup_id: Mapped[int] = mapped_column(ForeignKey("warmups.id"), index=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"), index=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id"), index=True)
    status: Mapped[OperatorTaskStatus] = mapped_column(
        Enum(OperatorTaskStatus),
        default=OperatorTaskStatus.OPEN,
        index=True,
    )
    reason: Mapped[str | None] = mapped_column(Text)
    assigned_to: Mapped[str | None] = mapped_column(String(255), index=True)
    resolved_by: Mapped[str | None] = mapped_column(String(255), index=True)
    resolution: Mapped[OperatorTaskResolution | None] = mapped_column(
        Enum(OperatorTaskResolution),
        index=True,
    )
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)

    warmup: Mapped["Warmup"] = relationship(back_populates="operator_tasks")
    client: Mapped["Client"] = relationship(back_populates="operator_tasks")
    campaign: Mapped["Campaign"] = relationship(back_populates="operator_tasks")


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        Index("ix_messages_warmup_created", "warmup_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    warmup_id: Mapped[int | None] = mapped_column(ForeignKey("warmups.id"), index=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"), index=True)
    direction: Mapped[MessageDirection] = mapped_column(Enum(MessageDirection))
    text: Mapped[str] = mapped_column(Text)
    idempotency_key: Mapped[str | None] = mapped_column(String(255), unique=True, index=True)
    external_message_id: Mapped[str | None] = mapped_column(String(255), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)

    warmup: Mapped["Warmup"] = relationship(back_populates="messages")
    client: Mapped["Client"] = relationship(back_populates="messages")


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        Index("ix_jobs_status_created", "status", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    type: Mapped[JobType] = mapped_column(Enum(JobType), index=True)
    status: Mapped[JobStatus] = mapped_column(Enum(JobStatus), default=JobStatus.PENDING, index=True)
    offer_id: Mapped[int | None] = mapped_column(ForeignKey("offers.id"), index=True)
    total_count: Mapped[int] = mapped_column(Integer, default=0)
    processed_count: Mapped[int] = mapped_column(Integer, default=0)
    payload_json: Mapped[str | None] = mapped_column(Text)
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        Index("ix_notifications_status_created", "status", "created_at"),
        Index("ix_notifications_type_created", "type", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    type: Mapped[NotificationType] = mapped_column(Enum(NotificationType), index=True)
    status: Mapped[NotificationStatus] = mapped_column(
        Enum(NotificationStatus),
        default=NotificationStatus.UNREAD,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(255))
    message: Mapped[str] = mapped_column(Text)
    payload_json: Mapped[str | None] = mapped_column(Text)
    campaign_id: Mapped[int | None] = mapped_column(ForeignKey("campaigns.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime)


class OutboxMessageQueue(Base):
    __tablename__ = "outbox_message_queue"
    __table_args__ = (
        Index("ix_outbox_message_queue_status_created", "status", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    type: Mapped[OutboxMessageType] = mapped_column(Enum(OutboxMessageType), index=True)
    status: Mapped[OutboxMessageStatus] = mapped_column(
        Enum(OutboxMessageStatus),
        default=OutboxMessageStatus.PENDING,
        index=True,
    )
    payload_json: Mapped[str] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime)
