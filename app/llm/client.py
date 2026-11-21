"""LLM client interface (llm reply mode only). Method name matches tests/conftest.py FakeLLMClient."""
from typing import Protocol


class LLMClient(Protocol):
    def complete(self, system_prompt: str, messages: list[dict], **kwargs) -> str:
        """Return the model's text. May raise on timeout or provider failure."""
        ...
