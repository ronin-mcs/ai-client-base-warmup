from app.llm.base import LlmAdapter


class OpenAiLlmAdapter(LlmAdapter):
    """LLM adapter placeholder.

    The real OpenAI SDK integration will be added when we implement warmup
    message generation.
    """

    def generate(self, *, prompt: str) -> str:
        raise NotImplementedError("OpenAI LLM adapter is not implemented yet")
