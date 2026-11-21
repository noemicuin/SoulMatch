# Next steps

## Current state: MVP base

This branch is the MVP base. It contains:

- Shared setup: config, the four tables (User, Match, Message, Session), persona schema.
- Dev A: session create/join with signed cookie, profile, gender-only feed with instant Tinder-style swipe,
  client-safe serializers, REST routers, partner chat backend (`/ws/partner`), onboarding / feed / match / matches pages.
- Dev B: 36-persona bank (Catfish, Ghoster, Dry Texter), seeder, Behavior Director, scripted Reply Generator,
  single-call LLM client and prompt builder (llm mode with scripted fallback), Bot Chat Engine,
  bot chat WebSocket (`/ws/bot-chat/{match_id}`) and history endpoint.

Not done yet (see `.kiro/specs/couples-dating-app-simulator/tasks.md`):

- 3.7 chat page shell, 3.9 partner chat panel (Dev A)
- 4.9 overdue-reply recovery (Dev B)
- 5.x wiring the chat page to the WebSocket, nav links, README, final checkpoint
- Optional property and unit test tasks

Known issues:

- `money_requested` Moment is stored with `created_at = now` while its money-ask message is dated at its due time,
  so history can show the Moment a few seconds early (`app/services/bot_chat.py`).
- `Message` has no `scheduled_at` / `delivered_at` / `read_status` columns; due time is stored in `created_at`.
- The full test suite has not been verified in one run (it timed out once); individual test files passed.

## Planned change (Dev B): replace the LLM code with an OpenAI Agents SDK agentic loop

Swap out the single-call LLM path for an agent loop built on the OpenAI Agents SDK (`openai-agents`).
There should be no single-shot LLM call anywhere after the swap.

- Remove `app/llm/client.py` (RealLLMClient, build_llm_client) and `app/llm/prompts.py`, and the `llm` REPLY_MODE.
- Add `app/agents/`:
  - A centralized prompt file with the overall task instruction for every bot: how to act and how not to act.
  - A character spec per persona (identity, personality, speaking style, archetype, natural-language directive,
    do / don't lists), stored in the existing `agentic_directive` JSON column.
  - Function tools the agent calls to act, for example `send_message`, `ghost`, `ask_for_money`.
  - Guardrails and a runner with a max-turns limit and timeout.
- The agent decides how to act. Code keeps hard limits: ghosting is final, money asks are fictional text only
  (no links, account numbers or real payment details), never reveal being an AI, non-explicit, never sees partner chat.
- `behavior.py` becomes a thin hard-limit guard and per-turn context provider.
- Scripted lines from `script_bank` stay only as the fallback when the agent run fails, times out, or there is no API key.
- REPLY_MODE becomes `agent` (default when `OPENAI_API_KEY` is set) or `scripted`.
- Tests mock the Runner/model; no network calls.

The spec (design, requirements, tasks) still describes the single-call LLM approach and needs updating for this change.
