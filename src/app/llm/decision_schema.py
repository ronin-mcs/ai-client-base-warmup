import json
from typing import Any

from app.llm.base import LlmAction, LlmDecision


class InvalidLlmDecisionError(Exception):
    pass


LLM_DECISION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "action": {
            "type": "string",
            "enum": [
                LlmAction.SEND_MESSAGE.value,
                LlmAction.HANDOFF_TO_OPERATOR.value,
                LlmAction.COMPLETE_WARMUP.value,
                LlmAction.SKIP.value,
            ],
        },
        "message_text": {
            "type": ["string", "null"],
        },
        "reason": {
            "type": ["string", "null"],
        },
        "confidence": {
            "type": ["number", "null"],
            "minimum": 0,
            "maximum": 1,
        },
    },
    "required": ["action", "message_text", "reason", "confidence"],
}


def parse_llm_decision(raw_text: str) -> LlmDecision:
    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise InvalidLlmDecisionError("LLM response is not valid JSON") from exc

    if not isinstance(data, dict):
        raise InvalidLlmDecisionError("LLM response JSON must be an object")

    try:
        action = LlmAction(str(data["action"]))
    except (KeyError, ValueError) as exc:
        raise InvalidLlmDecisionError("Invalid or missing LLM action") from exc

    message_text = data.get("message_text")
    reason = data.get("reason")
    confidence = data.get("confidence")

    if message_text is not None and not isinstance(message_text, str):
        raise InvalidLlmDecisionError("message_text must be string or null")

    if reason is not None and not isinstance(reason, str):
        raise InvalidLlmDecisionError("reason must be string or null")

    if confidence is not None:
        if isinstance(confidence, bool) or not isinstance(confidence, int | float):
            raise InvalidLlmDecisionError("confidence must be number or null")
        if not 0 <= float(confidence) <= 1:
            raise InvalidLlmDecisionError("confidence must be between 0 and 1")
        confidence = float(confidence)

    if action == LlmAction.SEND_MESSAGE and not message_text:
        raise InvalidLlmDecisionError("send_message requires message_text")

    if action != LlmAction.SEND_MESSAGE and message_text:
        raise InvalidLlmDecisionError(
            "message_text must be null for non-send_message actions"
        )

    return LlmDecision(
        action=action,
        message_text=message_text,
        reason=reason,
        confidence=confidence,
    )


def safe_fallback_decision(*, reason: str) -> LlmDecision:
    return LlmDecision(
        action=LlmAction.HANDOFF_TO_OPERATOR,
        message_text=None,
        reason=reason,
        confidence=None,
    )
