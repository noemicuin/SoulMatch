"""Run the persona agent for one user message and build its ``agent_run`` log row.

``run_turn`` never raises: on any failure, timeout, or when the agent does not act, it
returns ``decision=None`` and the caller uses the scripted fallback. The caller adds
``TurnResult.row`` to its own database session so the log is written in the same
transaction (a second SQLite connection would block on the open write lock).
"""

import asyncio
import logging
import threading
import time
import uuid
from collections.abc import Coroutine
from dataclasses import dataclass
from typing import Any, TypeVar

from agents import Agent, ModelSettings, RunConfig, Runner, Tool, set_default_openai_key
from agents.agent import ToolsToFinalOutputResult
from agents.items import ToolCallItem, ToolCallOutputItem
from openinference.instrumentation import using_attributes

from app.agents.characters import build_character
from app.agents.guardrails import check_text
from app.agents.prompts import build_instructions
from app.agents.schemas import (
    AskForMoney,
    HistoryItem,
    SendMessage,
    TurnDecision,
    TurnInput,
    Unmatch,
    UserSummary,
)
from app.agents.tools import TurnContext, tools_for
from app.agents.tracing import setup_tracing, trace_metadata
from app.config import Settings, get_settings
from app.models import AgentRun

logger = logging.getLogger(__name__)
T = TypeVar("T")
HISTORY_FOR_AGENT = 12


@dataclass
class TurnResult:
    decision: TurnDecision | None
    run_id: str
    row: AgentRun
    error: str | None = None


def _stop_when_acted(ctx: Any, _results: Any) -> ToolsToFinalOutputResult:
    """End the run as soon as a tool has stored a valid decision on the run context."""
    acted = ctx.context.decision is not None
    return ToolsToFinalOutputResult(is_final_output=acted, final_output="acted" if acted else None)


def _build_agent(bot: Any, settings: Settings, ctx: TurnContext) -> Agent[TurnContext]:
    char = build_character(bot)
    return Agent[TurnContext](
        name=f"persona:{getattr(bot, 'persona_id', None) or char.name}",
        instructions=build_instructions(char),
        model=settings.persona_model,
        model_settings=ModelSettings(tool_choice="required"),
        tools=list[Tool](tools_for(ctx.allowed_tools)),
        tool_use_behavior=_stop_when_acted,
    )


def _photo_caption(user: Any) -> str:
    from app.services import uploads

    return uploads.caption_for(getattr(user, "avatar", None))


def build_turn_input(
    *,
    user: Any,
    history: list[HistoryItem],
    turn_count: int,
    interest: float,
    money_requested: bool,
    message: str,
    local_time: str = "",
    is_opener: bool = False,
    style_hint: str = "",
) -> TurnInput:
    return TurnInput(
        turn_count=turn_count,
        interest_level=interest,
        money_already_requested=money_requested,
        user=UserSummary(
            name=getattr(user, "display_name", "") or "",
            age=getattr(user, "age", None),
            gender=getattr(user, "gender", "") or "",
            bio=getattr(user, "bio", "") or "",
            interests=list(getattr(user, "interests", None) or []),
            photo=_photo_caption(user),
        ),
        history=history[-HISTORY_FOR_AGENT:],
        latest_user_message=message,
        local_time=local_time,
        is_opener=is_opener,
        style_hint=style_hint,
    )


async def _run_agent(
    agent: Agent[TurnContext],
    payload: str,
    ctx: TurnContext,
    settings: Settings,
    meta: dict[str, str],
    group_id: str,
) -> Any:
    # using_attributes tags every span of this run in Phoenix (searchable by run_id, persona, etc.).
    with using_attributes(session_id=group_id, metadata=dict(meta)):
        return await asyncio.wait_for(
            Runner.run(
                agent,
                payload,
                context=ctx,
                max_turns=settings.agent_max_turns,
                run_config=RunConfig(workflow_name="persona_turn", group_id=group_id, trace_metadata=meta),
            ),
            timeout=settings.agent_timeout_seconds,
        )


_loop: asyncio.AbstractEventLoop | None = None
_loop_lock = threading.Lock()


def _get_loop() -> asyncio.AbstractEventLoop:
    """One long-lived event loop on a daemon thread. The SDK caches its HTTP client, which
    is tied to the loop it first ran on, so every run must use the same loop."""
    global _loop
    with _loop_lock:
        if _loop is None or _loop.is_closed():
            loop = asyncio.new_event_loop()
            threading.Thread(target=loop.run_forever, name="agent-loop", daemon=True).start()
            _loop = loop
        return _loop


def _run_sync(coro: Coroutine[Any, Any, T]) -> T:
    """Run a coroutine to completion from sync code (safe with or without a running loop here)."""
    return asyncio.run_coroutine_threadsafe(coro, _get_loop()).result()


def _field(raw: Any, key: str) -> Any:
    return raw.get(key) if isinstance(raw, dict) else getattr(raw, key, None)


def _tool_calls(result: Any) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    outputs: dict[str, Any] = {}
    for item in getattr(result, "new_items", []) or []:
        if isinstance(item, ToolCallOutputItem):
            out_raw: Any = item.raw_item
            cid = out_raw.get("call_id") if isinstance(out_raw, dict) else getattr(out_raw, "call_id", None)
            outputs[str(cid)] = item.output
    for item in getattr(result, "new_items", []) or []:
        if isinstance(item, ToolCallItem):
            call_raw: Any = item.raw_item
            calls.append(
                {
                    "name": _field(call_raw, "name"),
                    "arguments": _field(call_raw, "arguments"),
                    "output": outputs.get(str(_field(call_raw, "call_id"))),
                }
            )
    return calls


def _usage(result: Any) -> tuple[int, int]:
    usage = getattr(getattr(result, "context_wrapper", None), "usage", None)
    return int(getattr(usage, "input_tokens", 0) or 0), int(getattr(usage, "output_tokens", 0) or 0)


def run_turn(
    *,
    bot: Any,
    match: Any,
    user: Any,
    turn_input: TurnInput,
    money_requested: bool,
    ghosted: bool = False,
    settings: Settings | None = None,
) -> TurnResult:
    settings = settings or get_settings()
    run_id = uuid.uuid4().hex
    char = build_character(bot)
    # An opener is always a plain message: no money ask, ghosting or unmatch on hello.
    allowed = ("send_message",) if turn_input.is_opener else char.allowed_tools
    ctx = TurnContext(allowed_tools=allowed, money_requested=money_requested, ghosted=ghosted)
    row = AgentRun(
        run_id=run_id,
        match_id=match.id,
        session_id=match.session_id,
        bot_id=bot.id,
        persona_id=getattr(bot, "persona_id", None),
        archetype=char.archetype,
        model=settings.persona_model,
        turn_count=turn_input.turn_count,
        user_message=turn_input.latest_user_message,
    )
    started = time.monotonic()
    error: str | None = None
    result: Any = None
    try:
        if settings.openai_api_key:
            set_default_openai_key(settings.openai_api_key, use_for_tracing=False)
        setup_tracing(settings)
        agent = _build_agent(bot, settings, ctx)
        meta = trace_metadata(
            run_id=run_id,
            match_id=match.id,
            bot_id=bot.id,
            persona_id=row.persona_id,
            archetype=char.archetype,
            turn=turn_input.turn_count,
        )
        result = _run_sync(
            _run_agent(agent, turn_input.model_dump_json(), ctx, settings, meta, group_id=f"match-{match.id}")
        )
        if ctx.decision is None:
            # The model answered with plain text instead of a tool call: accept it as a message.
            text = str(getattr(result, "final_output", "") or "").strip()
            if text and check_text(text, settings.agent_max_response_chars) is None:
                ctx.decision = SendMessage(text=text)
                row.error = "implicit_message"
            else:
                error = "agent did not act"
    except TimeoutError:
        error = f"timeout after {settings.agent_timeout_seconds}s"
    except Exception as exc:  # noqa: BLE001 - any agent failure means scripted fallback
        error = f"{type(exc).__name__}: {exc}"
        logger.warning("agent run failed (%s)", error)

    decision = ctx.decision
    row.latency_ms = int((time.monotonic() - started) * 1000)
    row.tool_calls = _tool_calls(result)
    row.input_tokens, row.output_tokens = _usage(result)
    row.error = error or row.error
    row.fallback_used = decision is None
    row.action = decision.action if decision else "none"
    if decision is not None:
        if isinstance(decision, SendMessage):
            row.final_text = decision.text
        elif isinstance(decision, AskForMoney):
            row.final_text = decision.render()
        elif isinstance(decision, Unmatch):
            row.final_text = decision.parting_message or None
    return TurnResult(decision=decision, run_id=run_id, row=row, error=error)
