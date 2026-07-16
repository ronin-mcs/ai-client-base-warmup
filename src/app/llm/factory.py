import os

from app.db_adapters.llm import DefaultLlmModelConfig
from app.llm.base import LlmAdapter, LlmPermanentError
from app.llm.openai_adapter import OpenAiLlmAdapter
from app.models import LlmProviderKind


class LlmAdapterFactoryError(LlmPermanentError):
    pass


def create_llm_adapter_from_config(config: DefaultLlmModelConfig) -> LlmAdapter:
    provider = config.provider
    model = config.model

    if provider.provider == LlmProviderKind.OPENAI:
        api_key = _read_api_key(provider.api_key_env_name)
        return OpenAiLlmAdapter(
            api_key=api_key,
            base_url=provider.base_url,
            model=model.model,
            default_temperature=model.temperature,
            default_max_output_tokens=model.max_output_tokens,
        )

    raise LlmAdapterFactoryError(f"Unsupported LLM provider: {provider.provider}")


def create_default_env_llm_adapter() -> LlmAdapter:
    """Development fallback when llm_models are not configured yet."""
    return OpenAiLlmAdapter()


def _read_api_key(api_key_env_name: str | None) -> str | None:
    if not api_key_env_name:
        return None

    return os.getenv(api_key_env_name)
