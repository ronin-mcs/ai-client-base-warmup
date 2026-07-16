from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


class LlmError(Exception):
    """Base exception for failures reported by an LLM provider."""


class LlmPermanentError(LlmError):
    """A retry cannot succeed without changing configuration or input."""


class LlmTransientError(LlmError):
    """A retry may succeed without changing configuration or input."""


class LlmAction(StrEnum):
    SEND_MESSAGE = "send_message"
    HANDOFF_TO_OPERATOR = "handoff_to_operator"
    COMPLETE_WARMUP = "complete_warmup"
    SKIP = "skip"


@dataclass(frozen=True)
class LlmGenerateRequest:
    prompt: str
    model: str | None = None
    temperature: float | None = None
    max_output_tokens: int | None = None


@dataclass(frozen=True)
class LlmDecision:
    action: LlmAction
    message_text: str | None = None
    reason: str | None = None
    confidence: float | None = None


class LlmAdapter(Protocol):
    def decide(self, *, request: LlmGenerateRequest) -> LlmDecision:
        pass
