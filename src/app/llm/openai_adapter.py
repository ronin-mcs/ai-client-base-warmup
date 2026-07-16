import logging
import os
from typing import Any
from urllib.parse import urlparse

from openai import APIConnectionError, APIStatusError, OpenAI

from app.llm.base import (
    LlmAdapter,
    LlmDecision,
    LlmGenerateRequest,
    LlmPermanentError,
    LlmTransientError,
)
from app.llm.decision_schema import (
    InvalidLlmDecisionError,
    LLM_DECISION_SCHEMA,
    parse_llm_decision,
    safe_fallback_decision,
)


class OpenAiConfigError(LlmPermanentError):
    pass


logger = logging.getLogger(__name__)


class OpenAiLlmAdapter(LlmAdapter):
    """OpenAI implementation of LlmAdapter.

    Uses Structured Outputs and still validates the parsed JSON locally.
    """

    def __init__(
        self,
        *,
        client: OpenAI | None = None,
        model: str | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
        default_temperature: float | None = None,
        default_max_output_tokens: int | None = None,
        max_retries: int = 1,
    ) -> None:
        client_kwargs = {}
        actual_api_key = api_key or os.getenv("OPENAI_API_KEY")
        actual_base_url = base_url or os.getenv("OPENAI_BASE_URL")

        if client is None and not actual_api_key:
            raise OpenAiConfigError("OPENAI_API_KEY is required")
        if actual_base_url:
            parsed_base_url = urlparse(actual_base_url)
            if parsed_base_url.scheme not in {"http", "https"} or not parsed_base_url.netloc:
                raise OpenAiConfigError(
                    "OPENAI_BASE_URL must be an absolute http:// or https:// URL"
                )
        if actual_api_key:
            client_kwargs["api_key"] = actual_api_key
        if actual_base_url:
            client_kwargs["base_url"] = actual_base_url

        self.client = client or OpenAI(**client_kwargs)
        self.model = model or os.getenv("OPENAI_MODEL", "gpt-4.1-mini")
        self.default_temperature = default_temperature
        self.default_max_output_tokens = default_max_output_tokens
        self.max_retries = max_retries

    def decide(self, *, request: LlmGenerateRequest) -> LlmDecision:
        model = request.model or self.model
        temperature = request.temperature
        if temperature is None:
            temperature = self.default_temperature

        max_output_tokens = request.max_output_tokens
        if max_output_tokens is None:
            max_output_tokens = self.default_max_output_tokens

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
                    temperature=temperature,
                    max_output_tokens=max_output_tokens,
                )
                return parse_llm_decision(raw_text)
            except APIConnectionError as exc:
                if _has_unsupported_protocol_cause(exc):
                    raise LlmPermanentError(
                        "OpenAI connection configuration is invalid: URL or proxy URL "
                        "must include http:// or https://"
                    ) from exc
                raise LlmTransientError(f"OpenAI connection failed: {exc}") from exc
            except APIStatusError as exc:
                error_info = get_openai_error_info(exc)
                error_message = _format_openai_error(error_info)
                if _is_transient_openai_status_error(exc):
                    raise LlmTransientError(error_message) from exc
                raise LlmPermanentError(error_message) from exc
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


def is_openai_quota_or_billing_error(exc: APIStatusError) -> bool:
    error_info = get_openai_error_info(exc)
    status_code = error_info.get("status_code")
    error_code = str(error_info.get("code") or "").lower()
    error_type = str(error_info.get("type") or "").lower()
    message = str(error_info.get("message") or "").lower()

    if error_code in {"insufficient_quota", "billing_not_active"}:
        return True

    if status_code == 402:
        return True

    if status_code == 429 and (
        "quota" in error_code
        or "quota" in error_type
        or "billing" in error_type
        or "quota" in message
        or "billing" in message
        or "credit" in message
    ):
        return True

    return False


def _is_transient_openai_status_error(exc: APIStatusError) -> bool:
    if is_openai_quota_or_billing_error(exc):
        return False

    status_code = getattr(exc, "status_code", None)
    return status_code in {408, 409, 429} or (
        isinstance(status_code, int) and status_code >= 500
    )


def _has_unsupported_protocol_cause(exc: BaseException) -> bool:
    current: BaseException | None = exc
    while current is not None:
        if current.__class__.__name__ == "UnsupportedProtocol":
            return True
        current = current.__cause__
    return False


def _format_openai_error(error_info: dict[str, Any]) -> str:
    status_code = error_info.get("status_code")
    error_code = error_info.get("code")
    message = error_info.get("message") or "OpenAI request failed"
    return f"OpenAI API error status={status_code} code={error_code}: {message}"


def get_openai_error_info(exc: APIStatusError) -> dict[str, Any]:
    body = getattr(exc, "body", None)
    error_body = body.get("error") if isinstance(body, dict) else None
    if not isinstance(error_body, dict):
        error_body = {}

    return {
        "status_code": getattr(exc, "status_code", None),
        "code": error_body.get("code") or getattr(exc, "code", None),
        "type": error_body.get("type") or getattr(exc, "type", None),
        "message": error_body.get("message") or str(exc),
    }
