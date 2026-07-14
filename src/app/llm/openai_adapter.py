import json
import os
from typing import Any

from openai import OpenAI

from app.llm.base import LlmAction, LlmAdapter, LlmDecision, LlmGenerateRequest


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


class OpenAiLlmAdapter(LlmAdapter):
    """OpenAI implementation of LlmAdapter.

    Uses Structured Outputs and still validates the parsed JSON locally.
    """

    def __init__(
        self,
        *,
        client: OpenAI | None = None,
        model: str | None = None,
        max_retries: int = 1,
    ) -> None:
        client_kwargs = {}
        if os.getenv("OPENAI_API_KEY"):
            client_kwargs["api_key"] = os.getenv("OPENAI_API_KEY")
        if os.getenv("OPENAI_BASE_URL"):
            client_kwargs["base_url"] = os.getenv("OPENAI_BASE_URL")

        self.client = client or OpenAI(**client_kwargs)
        self.model = model or os.getenv("OPENAI_MODEL", "gpt-4.1-mini")
        self.max_retries = max_retries

    def decide(self, *, request: LlmGenerateRequest) -> LlmDecision:
        model = request.model or self.model
        prompt = request.prompt
        last_error: Exception | None = None

        for attempt in range(self.max_retries + 1):
            actual_prompt = prompt
            if attempt > 0:
                actual_prompt = "\n\n".join(
                    [
                        prompt,
                        (
                            "Предыдущий ответ был невалидным для схемы LlmDecision. "
                            "Исправь ответ и верни только валидный JSON по указанной схеме."
                        ),
                    ]
                )

            try:
                raw_text = self._create_response(
                    prompt=actual_prompt,
                    model=model,
                    temperature=request.temperature,
                    max_output_tokens=request.max_output_tokens,
                )
                return parse_llm_decision(raw_text)
            except InvalidLlmDecisionError as exc:
                last_error = exc

        return safe_fallback_decision(
            reason=f"LLM returned invalid decision JSON: {last_error}"
        )

    def _create_response(
        self,
        *,
        prompt: str,
        model: str,
        temperature: float | None,
        max_output_tokens: int | None,
    ) -> str:
        kwargs: dict[str, Any] = {
            "model": model,
            "input": prompt,
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": "llm_decision",
                    "strict": True,
                    "schema": LLM_DECISION_SCHEMA,
                }
            },
        }
        if temperature is not None:
            kwargs["temperature"] = temperature
        if max_output_tokens is not None:
            kwargs["max_output_tokens"] = max_output_tokens

        response = self.client.responses.create(**kwargs)
        output_text = getattr(response, "output_text", None)
        if not output_text:
            raise InvalidLlmDecisionError("OpenAI response did not contain output_text")
        return str(output_text)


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
