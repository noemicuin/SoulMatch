"""Local LLM tracing. Spans go to Arize Phoenix when PHOENIX_COLLECTOR_ENDPOINT is set.
Every run is also written to the ``agent_run`` table (see runner), so both can be searched.
Without an endpoint the SDK's own tracing is switched off, so chats are not exported anywhere.
"""

import logging
from typing import Any

from agents import set_tracing_disabled

from app.config import Settings

logger = logging.getLogger(__name__)
_configured = False


def setup_tracing(settings: Settings) -> bool:
    """Idempotent. Returns True when Phoenix tracing is active."""
    global _configured
    if _configured:
        return bool(settings.phoenix_collector_endpoint)
    _configured = True
    if not settings.phoenix_collector_endpoint:
        set_tracing_disabled(True)
        return False
    try:
        from openinference.instrumentation.openai_agents import OpenAIAgentsInstrumentor
        from phoenix.otel import register

        provider = register(
            project_name=settings.phoenix_project_name,
            endpoint=settings.phoenix_collector_endpoint.rstrip("/") + "/v1/traces",
            auto_instrument=False,
            batch=True,
        )
        OpenAIAgentsInstrumentor().instrument(tracer_provider=provider)
        logger.info("Phoenix tracing on: %s", settings.phoenix_collector_endpoint)
        return True
    except Exception as exc:  # noqa: BLE001 - tracing must never break chat
        logger.warning("Phoenix tracing unavailable (%s: %s); tracing off", type(exc).__name__, exc)
        set_tracing_disabled(True)
        return False


def trace_metadata(**fields: Any) -> dict[str, str]:
    """Agents SDK trace metadata must be string to string."""
    return {k: str(v) for k, v in fields.items() if v is not None}
