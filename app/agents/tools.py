"""Action tools for the persona agent.

Every tool validates its arguments with the Pydantic models in ``schemas`` and checks the
persona's permissions. On a problem it returns an error string, so the model can retry.
On success it stores the decision on the run context; the runner stops the run then.
Tools never write to the database: ``bot_chat`` persists the decision.
"""

from dataclasses import dataclass
from typing import Any

from agents import FunctionTool, RunContextWrapper, function_tool
from pydantic import TypeAdapter, ValidationError

from app.agents.schemas import (
    AskForMoney,
    Ghost,
    MoneyScenario,
    SendMessage,
    TurnDecision,
    Unmatch,
)

_decision_adapter: TypeAdapter[Any] = TypeAdapter(TurnDecision)


@dataclass
class TurnContext:
    allowed_tools: tuple[str, ...]
    money_requested: bool = False
    ghosted: bool = False
    decision: SendMessage | AskForMoney | Unmatch | Ghost | None = None


def _first_error(exc: ValidationError) -> str:
    err = exc.errors()[0]
    where = ".".join(str(p) for p in err["loc"])
    return f"Invalid {where}: {err['msg']}".replace("Value error, ", "")


def _commit(ctx: TurnContext, tool: str, decision: Any) -> str | None:
    """Return an error string, or None after storing the decision."""
    if tool not in ctx.allowed_tools:
        return f"You are not allowed to use {tool}."
    if ctx.ghosted:
        return "You have already ghosted this user."
    if ctx.decision is not None:
        return "You already acted this turn."
    ctx.decision = _decision_adapter.validate_python(decision)
    return "done"


@function_tool
def send_message(ctx: RunContextWrapper[TurnContext], text: str) -> str:
    """Send a normal in-character text message to the user."""
    try:
        decision = SendMessage(text=text)
    except ValidationError as exc:
        return _first_error(exc)
    return _commit(ctx.context, "send_message", decision) or "done"


@function_tool
def ask_for_money(
    ctx: RunContextWrapper[TurnContext], scenario: MoneyScenario, amount: int, lead_in: str = ""
) -> str:
    """Ask the user for money for a fictional emergency. The app supplies the exact request
    wording from the scenario and amount. lead_in is an optional short in-character line before it.
    Allowed once per chat."""
    if ctx.context.money_requested:
        return "You already asked for money in this chat. Do not ask again."
    try:
        decision = AskForMoney(scenario=scenario, amount=amount, lead_in=lead_in)
    except ValidationError as exc:
        return _first_error(exc)
    return _commit(ctx.context, "ask_for_money", decision) or "done"


@function_tool
def unmatch(
    ctx: RunContextWrapper[TurnContext],
    reason: str,
    parting_message: str = "",
) -> str:
    """End the match. reason is one of: lost_interest, suspicious, hostile_user, found_someone_else, user_in_distress.
    parting_message is an optional short last message."""
    try:
        decision = Unmatch.model_validate({"reason": reason, "parting_message": parting_message})
    except ValidationError as exc:
        return _first_error(exc)
    return _commit(ctx.context, "unmatch", decision) or "done"


@function_tool
def ghost(ctx: RunContextWrapper[TurnContext]) -> str:
    """Stop replying to this user permanently. The match stays but you never answer again."""
    return _commit(ctx.context, "ghost", Ghost()) or "done"


_ALL: dict[str, FunctionTool] = {
    "send_message": send_message,
    "ask_for_money": ask_for_money,
    "unmatch": unmatch,
    "ghost": ghost,
}


def tools_for(allowed: tuple[str, ...]) -> list[FunctionTool]:
    return [_ALL[name] for name in allowed]
