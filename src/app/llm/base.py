from typing import Protocol


class LlmAdapter(Protocol):
    def generate(self, *, prompt: str) -> str:
        pass
