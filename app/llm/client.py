"""LLM client (llm reply mode only). Method name matches tests/conftest.py FakeLLMClient.

``build_llm_client`` returns None unless reply mode is ``llm`` and an API key is set, so no
provider SDK is imported or called in scripted mode.
"""
from __future__ import annotations

import logging
from typing import Optional, Protocol

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 2  # first try + one retry


class LLMError(RuntimeError):
    """Failure signal: provider error, timeout, or empty response after the retry."""


class LLMClient(Protocol):
    def complete(self, system_prompt: str, messages: list[dict], **kwargs) -> str:
        """Return the model's text. May raise on timeout or provider failure."""
        ...


def truncate_response(text: str, max_chars: int) -> str:
    text = (text or "").strip()
    if len(text) <= max_chars:
        return text
    cut = text[:max_chars].rstrip()
    # Prefer ending on a sentence/word boundary.
    for sep in (". ", "! ", "? ", " "):
        idx = cut.rfind(sep)
        if idx >= max_chars // 2:
            return cut[: idx + (0 if sep == " " else 1)].rstrip()
    return cut


class RealLLMClient:
    """OpenAI-compatible or Anthropic client with timeout, length cap and one retry."""

    def __init__(
        self,
        provider: str,
        api_key: str,
        model: str,
        timeout_seconds: float = 8.0,
        max_response_chars: int = 300,
        base_url: Optional[str] = None,
    ):
        if provider not in ("openai", "anthropic"):
            raise ValueError(f"unsupported LLM provider: {provider}")
        if not api_key:
            raise ValueError("LLM api key is required")
        self.provider = provider
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.max_response_chars = max_response_chars
        self._api_key = api_key
        self._base_url = base_url
        self._sdk = None  # created lazily on first call

    def _sdk_client(self):
        if self._sdk is None:
            if self.provider == "openai":
                from openai import OpenAI

                self._sdk = OpenAI(
                    api_key=self._api_key,
                    base_url=self._base_url,
                    timeout=self.timeout_seconds,
                    max_retries=0,
                )
            else:
                from anthropic import Anthropic

                self._sdk = Anthropic(
                    api_key=self._api_key,
                    base_url=self._base_url,
                    timeout=self.timeout_seconds,
                    max_retries=0,
                )
        return self._sdk

    def _call(self, system_prompt: str, messages: list[dict]) -> str:
        sdk = self._sdk_client()
        max_tokens = max(32, self.max_response_chars // 2)
        if self.provider == "openai":
            resp = sdk.chat.completions.create(
                model=self.model,
                messages=[{"role": "system", "content": system_prompt}, *messages],
                max_tokens=max_tokens,
                timeout=self.timeout_seconds,
            )
            return resp.choices[0].message.content or ""
        resp = sdk.messages.create(
            model=self.model,
            system=system_prompt,
            messages=messages,
            max_tokens=max_tokens,
            timeout=self.timeout_seconds,
        )
        return "".join(getattr(b, "text", "") for b in resp.content)

    def complete(self, system_prompt: str, messages: list[dict], **kwargs) -> str:
        last_exc: Optional[BaseException] = None
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                text = truncate_response(self._call(system_prompt, messages), self.max_response_chars)
                if not text:
                    raise LLMError("empty response")
                return text
            except Exception as exc:  # noqa: BLE001 - any provider/network failure
                last_exc = exc
                logger.warning(
                    "LLM call failed (attempt %d/%d, provider=%s): %s: %s",
                    attempt, MAX_ATTEMPTS, self.provider, type(exc).__name__, exc,
                )
        raise LLMError(f"LLM request failed after {MAX_ATTEMPTS} attempts") from last_exc


def build_llm_client(settings) -> Optional[RealLLMClient]:
    """Return a real client only in llm mode with an API key; otherwise None (scripted)."""
    if getattr(settings, "reply_mode", "scripted") != "llm" or not getattr(settings, "llm_api_key", None):
        return None
    return RealLLMClient(
        provider=settings.llm_provider,
        api_key=settings.llm_api_key,
        model=settings.llm_model,
        timeout_seconds=settings.llm_timeout_seconds,
        max_response_chars=settings.llm_max_response_chars,
    )
