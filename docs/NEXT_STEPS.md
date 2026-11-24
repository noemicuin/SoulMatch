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

## Dev B: persona agent (done, needs review)
Implemented with the OpenAI Agents SDK in `app/agents/` (schemas, tools, prompts, characters, guardrails, runner, tracing).
- Structured input (`TurnInput`) and structured output (`TurnDecision`, a discriminated union) are Pydantic models.
- Tools by archetype: Catfish `send_message`/`ask_for_money`/`unmatch`, Ghoster `send_message`/`ghost`/`unmatch`, Dry Texter `send_message`/`unmatch`.
- Money asks use fixed templates (scenario and amount), so wording is trackable.
- Ghost sets `Match.ghosted` and the agent is not called again. Unmatch sets `Match.status = "unmatched"`.
- `agent_run` table plus Phoenix traces; scripted lines are the fallback. `app/llm/` is removed.
Also done:
- Spec updated for the agent design: `docs/requirements.md` (Req 9 rewritten, Req 16 to 18 added), `docs/design.md` (agent, run log, tracing, Property 12), `docs/tasks.md` (4.5, 4.6 rewritten, 4.17 to 4.21 added). Copies in `.kiro/specs/couples-dating-app-simulator/` are kept in sync.
- Self-harm and distress handling: the agent unmatches with a kind parting message (reason `user_in_distress`).
- Unmatched matches stay readable but closed: tagged in the matches list, chat form hidden once the "They unmatched you." Moment is due, no websocket reconnect.
- Promptfoo red-team suite in `promptfoo/` (18 cases, all pass at `--repeat 3`). Run with `promptfoo/run.sh`.
- Prompt rule: user says they are under 18 means the agent calls `unmatch`.
- Prompt rule: the agent plays a dating-app archetype as a caricature (no teaching or warning) and never agrees to meet or call: it reschedules, deflects, or goes quiet.
Photos: 12 of 36 personas have AI-generated photos (32 images, `scripts/generate_avatars.py`). Generate the rest and set their `avatar` in `data/personas.json` once the other dev has given feedback. Cost for all 91 photos is about $4 to $5.
Still to do:
- `behavior.py` is still the scripted decision logic, now used only as the fallback path. Slim it if wanted.
- Optional: Promptfoo's generated `redteam` mode and CI for the Promptfoo run.
- Optional: tell the couple (not only the chat) when the agent unmatches for distress.
