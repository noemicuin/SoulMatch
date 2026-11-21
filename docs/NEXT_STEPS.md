# Progress and next steps

## Current state: basic MVP working

All required tasks in `.kiro/specs/couples-dating-app-simulator/tasks.md` are done (1-6).
`pytest` runs 99 tests in a few seconds, including an end-to-end smoke test (`tests/test_e2e_smoke.py`):
create session, partner joins, swipe to a match, open chat, get a bot reply, partner chat both ways.

What works:

- Session create/join with a join code and a signed cookie, two players per session.
- Profiles, gender-only feed with a stable shuffle, Tinder-style instant match on like.
- 36 personas (12 each of Catfish, Ghoster, Dry Texter) seeded into the User table.
- Bot chat over WebSocket (`/ws/bot-chat/{match_id}`): Behavior Director decides ghosting and money asks,
  scripted replies by default, optional single-call LLM mode with scripted fallback.
- Delayed replies with a speed multiplier, overdue-reply recovery on startup and on history load.
- Partner chat over WebSocket (`/ws/partner`) with history and sharing a bot chat excerpt.
- Pages: onboarding, welcome/join code, browse, match screen, matches list, chat, partner chat.

Not done:

- Optional property and unit test tasks (3.10-3.15, 4.10-4.16, 5.3) are still open.
- The chat and partner chat JavaScript has not been checked in a real browser.

Known issues:

- `Message` has no `scheduled_at` / `delivered_at` / `read_status` columns; a reply's due time is stored in `created_at`.
- A Moment received live over the WebSocket has no id, so it can show twice if history reloads after a reconnect.
- Removed personas are not deleted from the database when the persona file changes (seeder only upserts).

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
