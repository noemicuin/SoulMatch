# Implementation Plan: Couples Dating App Simulator (SoulMatch)

## Overview

Python monolith (FastAPI, SQLModel/SQLite, Jinja2 + HTMX) built by two developers in parallel. Shared setup comes first and fixes the contracts: the core four-table models, the service interface stubs, and the persona JSON format. After the shared checkpoint, Dev A builds the app shell (sessions, profiles, feed, swipes, pages, partner chat) and Dev B builds the bots (personas, seeder, Behavior Director, Reply Generator, Persona Agent with tools and tracing, Bot Chat Engine, bot chat WebSocket, Promptfoo red-team suite). Integration then wires the chat page to the bot engine.

Each task title carries its owner: **[Shared]**, **[Dev A]**, **[Dev B]**, or **[Both]**.

File ownership (prevents merge conflicts after shared setup):

- Dev A owns: `app/services/session.py`, `auth.py`, `profile.py`, `matchmaking.py`, `app/serializers.py`, `app/routers/{session,profile,feed,matches,pages,partner}.py`, `app/ws/partner_hub.py`, `app/templates/*` and `app/static/*` (except `static/js/bot_chat.js`), and test files for Properties 1, 2, 3, 6, 7.
- Dev B owns: `data/personas.json`, `app/services/{seeder,behavior,reply_generator,bot_chat}.py`, `app/agents/*`, `promptfoo/*`, `scripts/agent_smoke.py`, `app/ws/{hub,bot_chat}.py`, `app/routers/bot_chat_ws.py`, and test files for Properties 4, 5, 8, 9, 10, 11, 12.
- Shared files (`main.py`, `config.py`, `models.py`, `persona_schema.py`, `tests/conftest.py`) are changed only in the shared section or the integration section.

Property tests use Hypothesis, are optional sub-tasks, run at least 100 examples, and carry the tag `Feature: couples-dating-app-simulator, Property N`.

## Tasks

- [x] 1. Shared setup (both developers, do first)
  - [x] 1.1 [Shared] Create project skeleton, config, and app entry point
    - Create `app/`, `app/routers/`, `app/services/`, `app/agents/`, `app/ws/`, `app/templates/`, `app/static/`, `data/`, `tests/`, `requirements.txt` (fastapi, uvicorn, sqlmodel, jinja2, pydantic-settings, python-dotenv, itsdangerous, openai-agents, openai, arize-phoenix-otel, openinference-instrumentation-openai-agents, pytest, pytest-asyncio, httpx, hypothesis), `.env.example`
    - Implement `app/config.py` with pydantic-settings: `REPLY_MODE` (`agent` or `scripted`, default `agent` when `OPENAI_API_KEY` is set), `OPENAI_API_KEY` (optional), `PERSONA_MODEL` (default `gpt-6-luna`), agent timeout, max turns and max response length, `PHOENIX_COLLECTOR_ENDPOINT` (optional), cookie secret, default speed multiplier. Stop startup with an error naming any missing required value
    - Implement `app/main.py`: app creation, static files, Jinja2 templates with autoescape, mounting of every router module (empty stubs created in 1.3), startup hook that creates tables then calls `seeder.seed_personas`
    - Implement `tests/conftest.py` with an in-memory SQLite fixture and no network or API key
    - _Requirements: 14.1, 14.2, 14.3, 14.4, 14.5, 9.9, 13.2, 13.3, 13.4_

  - [x] 1.2 [Shared] Define the SQLModel tables as the agreed contract (four core tables, plus `agent_run` added in 4.17)
    - Implement `app/models.py` with exactly User, Match, Message, Session and the columns in the design (bot-only nullable columns on User including `script_bank` and `agentic_directive` as JSON, Conversation_State columns on Match, `channel`, `is_shared_excerpt`, `moment_type` on Message)
    - Add unique constraints on Match (`user_id`, `bot_id`) and Session `join_code`
    - Add `create_db_and_tables()` for startup
    - _Requirements: 12.1, 12.2, 12.3, 6.6, 2.7, 14.4_

  - [x] 1.3 [Shared] Add service interface stubs and empty router modules
    - `app/services/matchmaking.py`: `get_feed(user, limit)`, `swipe(user, bot, direction) -> SwipeResult`, `get_matches(user)` raising `NotImplementedError`. `swipe` is documented to call `bot_chat.on_match(match)` when a match is created
    - `app/services/bot_chat.py`: `on_match(match)` (init Conversation_State, opener) and `handle_user_message(match, text) -> list[BotAction]` as stubs
    - `app/services/reply_generator.py`: `generate_reply(persona, action, conversation_state, history) -> str | None` stub
    - `app/services/seeder.py`: `seed_personas(path)` stub
    - Empty `APIRouter` modules: `routers/session.py`, `profile.py`, `feed.py`, `matches.py`, `pages.py`, `partner.py`, `bot_chat_ws.py`
    - _Requirements: 6.8, 7.1, 7.5, 5.1, 6.2, 15.1_

  - [x] 1.4 [Shared] Define the persona JSON format with stub personas
    - Implement `app/persona_schema.py`: Pydantic model for a persona (display name, age, gender, looking-for, bio, interests, avatar, personality, speaking style, archetype in Catfish/Ghoster/Dry_Texter, `likes_back`, `agentic_directive` with reply delay, ghosting trigger turn, money-request trigger turn, and `script_bank` with keys `opener`, `warm_reply`, `enthusiastic_reply`, `money_ask`, `one_word_or_stock`, `fallback`)
    - Create `data/personas.json` with three stub personas, one per archetype, each with valid directives and script banks
    - _Requirements: 4.3, 4.4, 4.8_

- [x] 2. Checkpoint - shared contracts agreed
  - Ensure all tests pass, ask the user if questions arise.

- [x] 3. Developer A track: app shell
  - [x] 3.1 [Dev A] Implement Session service and signed-cookie identity
    - `app/services/session.py`: `create_session(profile)` with unique Join_Code, status `open`, default speed multiplier, creator role; `join_session(join_code, profile)` that sets role `partner` and status `active` at exactly two users; reject unknown or full codes without changing data
    - `app/services/auth.py`: signed cookie (itsdangerous) issue and a `current_user` dependency, no password
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 3.7_

  - [x] 3.2 [Dev A] Implement Profile service
    - `app/services/profile.py`: create, read, update profile as columns on User; optional interests and avatar; reject age below 18; age is display only
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.8_

  - [x] 3.3 [Dev A] Implement gender-only feed and instant swipe
    - In `app/services/matchmaking.py`: `get_feed` filters on gender fit in both directions, excludes Bots with an existing Match, orders with a shuffle seeded from user ID and Session ID, applies the limit, no scoring and no LLM call
    - `swipe`: pass creates `passed`; like with `likes_back` true creates `matched` with `matched_at` in the same request and calls `bot_chat.on_match`; like with `likes_back` false creates `liked`; reject repeat swipes leaving the row unchanged; `get_matches` returns `matched` rows
    - Feed stays available while the Session is `open`
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 2.8, 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7, 6.8, 6.10, 3.8_

  - [x] 3.4 [Dev A] Implement client-safe serializers
    - `app/serializers.py`: expose Bots only as display name, age, bio, avatar, interests; expose Matches without Conversation_State
    - _Requirements: 11.1, 11.2, 11.4_

  - [x] 3.5 [Dev A] Implement REST routers
    - `POST /sessions`, `POST /sessions/join`, `GET/PUT /profile`, `GET /feed`, `POST /swipes`, `GET /matches`
    - Use `current_user`; restrict Match access to its owner; return clear errors for bad codes and invalid profiles
    - _Requirements: 1.2, 2.3, 2.4, 3.3, 3.4, 3.5, 5.4, 6.7, 11.3, 13.5_

  - [x] 3.6 [Dev A] Build onboarding, swipe feed, match screen, and matches list pages
    - `app/templates/base.html` (nav, HTMX served from `app/static/`), onboarding with 18+ confirmation and simulated-AI acknowledgement, join-code display, one-card feed with like and pass via HTMX, "It's a match!" screen that opens the Match chat, no indication on a non-match, matches list
    - Page routes in `routers/pages.py`; redirect to onboarding without a valid cookie
    - _Requirements: 3.6, 5.6, 5.7, 6.1, 6.3, 6.9, 13.1, 13.2, 13.3, 13.5_

  - [x] 3.7 [Dev A] Build the chat page shell
    - `app/templates/chat.html` and route in `routers/pages.py`: message list, input, typing indicator slot, Moment markers, "Delivered" and "Read" status display for ghosted Matches, share-excerpt control, history load on page open. No WebSocket logic yet (added in 5.1)
    - _Requirements: 8.3, 8.8, 12.7, 13.1, 11.4_

  - [x] 3.8 [Dev A] Implement partner chat backend
    - `app/ws/partner_hub.py` (connections keyed by user ID) and `routers/partner.py`: `/ws/partner`, `GET /partner/history` (time ordered), `POST /partner/share-excerpt`
    - Store with channel `partner` and Session ID; deliver only to the other Real_User; reject when the Session has fewer than two users, for empty or over-500-character text, and for excerpts from a Match the user does not own
    - _Requirements: 10.1, 10.2, 10.3, 10.5, 10.6, 10.7, 10.8, 10.9, 12.2_

  - [x] 3.9 [Dev A] Build the partner chat panel
    - `app/templates/partner.html`, `app/static/js/partner.js`, page route in `routers/partner.py`: live messages, shared-excerpt styling, history load on connect and reconnect
    - _Requirements: 10.10, 10.6, 13.1_

  - [ ]* 3.10 [Dev A] Write property test for deterministic like-back
    - **Property 1: Deterministic like-back**
    - **Validates: Requirements 6.2, 6.3, 6.4, 6.10**

  - [ ]* 3.11 [Dev A] Write property test for feed validity and stable order
    - **Property 2: Feed validity and stable order**
    - **Validates: Requirements 5.1, 5.2, 5.3, 5.4, 5.5**

  - [ ]* 3.12 [Dev A] Write property test for the two-user session
    - **Property 3: Two-user session**
    - **Validates: Requirements 2.1, 2.5, 2.6**

  - [ ]* 3.13 [Dev A] Write property test for hidden persona data
    - **Property 6: Hidden persona data**
    - **Validates: Requirements 11.1, 11.2**

  - [ ]* 3.14 [Dev A] Write property test for partner chat privacy
    - **Property 7: Partner chat privacy**
    - **Validates: Requirements 10.3, 10.4**

  - [ ]* 3.15 [Dev A] Write unit tests for session, profile, feed, and swipes
    - Create, join, third-user and bad-code rejection, under-18 rejection, repeat swipe rejection, feed available while Session is `open`
    - _Requirements: 1.1, 2.3, 2.4, 2.8, 3.5, 6.5_

- [x] 4. Developer B track: bots
  - [x] 4.1 [Dev B] Write the persona bank
    - Expand `data/personas.json` to about 36 personas, 12 per archetype, mixed genders so every looking-for combination has candidates of each type
    - Each has directive values (reply delay, ghosting trigger turn, money-request trigger turn) and a Script_Bank with several lines per key its archetype uses; profile quality matches the archetype (great, medium, generic); lines are short, in voice, never say the Bot is an AI, and money-ask lines are text only
    - _Requirements: 4.3, 4.4, 4.9, 4.10, 8.6_

  - [x] 4.2 [Dev B] Implement the persona seeder with validation
    - `app/services/seeder.py`: validate and upsert personas as Bot rows (kind `bot`, `session_id` empty) keyed by a stable identifier, store `script_bank` and `agentic_directive` as JSON
    - Reject age below 18, missing required Script_Bank keys per archetype, and lines empty after trimming or over 500 characters; on a missing file or invalid persona, stop startup with an error naming the file or persona
    - _Requirements: 4.1, 4.2, 4.5, 4.6, 4.7, 4.8, 4.9, 4.10_

  - [x] 4.3 [Dev B] Implement the Behavior Director
    - `app/services/behavior.py`: pure function of (agentic directive, Conversation_State, user message) returning Directive_Action (reply warmly, reply enthusiastically, one word or stock line, ask for money, stop replying), delay, reply or not, and tone directive
    - Ghoster stops at its trigger turn; Catfish asks for money at its trigger turn and on every later reply; Dry Texter uses the stock action from the first message
    - Interest_level heuristic from message length and question count; turn_count increment
    - _Requirements: 7.4, 7.5, 7.6, 8.1, 8.4, 8.5, 8.7_

  - [x] 4.4 [Dev B] Implement the Reply Generator in scripted mode
    - `app/services/reply_generator.py`: pick a line from the Bot's own Script_Bank for the action with no LLM call; deterministic by Bot, action, and state; Catfish and Ghoster skip lines already sent and restart from the first line when all are used; Dry Texter repeats its stock line; use `fallback` when the key is missing; return no text for stop replying
    - _Requirements: 15.1, 15.2, 15.3, 15.4, 15.5, 15.6, 15.9, 8.7_

  - [x] 4.5 [Dev B] Implement the Persona Agent (`app/agents/`)
    - `schemas.py`: Pydantic `TurnInput` and the `TurnDecision` union (`SendMessage`, `AskForMoney`, `Unmatch`, `Ghost`); fixed money scenarios with bounded amounts and fixed wording; `lead_in` length cap; distress unmatch requires a parting message
    - `guardrails.py`: reject links, payment details, AI reveals, explicit terms, and over-long text
    - `characters.py` and `prompts.py`: character spec from the bot row and `agentic_directive` (`directive`, `do`, `dont`), tool permissions per archetype, one central instruction text (how to act, how not to act, under-18 and distress rules)
    - `tools.py`: `send_message`, `ask_for_money`, `ghost`, `unmatch` as function tools that validate arguments, check permissions and the one-ask limit, and store the decision on the run context
    - `runner.py`: one run per user message with timeout and max turns, stop once a tool acts, never raise, build the `agent_run` row
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.5, 9.6, 9.7, 9.9, 9.11, 9.12, 7.2, 7.7, 10.4_
  - [x] 4.6 [Dev B] Wire the agent into the Reply Generator path with scripted fallback and no-key fallback
    - `config.py`: resolve `REPLY_MODE` to `agent` or `scripted`, falling back to `scripted` with a logged warning when the API key is missing
    - `reply_generator.py`: keep only scripted line selection (no LLM code); it is the fallback when a run fails, times out, or does not act
    - Remove `app/llm/` and the single-call LLM path
    - _Requirements: 15.7, 15.8, 9.8, 9.10_
  - [x] 4.7 [Dev B] Implement the Bot Chat Engine
    - `app/services/bot_chat.py`: `on_match` initializes Conversation_State from the directive and returns the opener when the archetype opens first; `handle_user_message` stores the `bot` message, updates state, runs the Persona Agent in agent mode (Behavior Director then Reply Generator as the fallback or in scripted mode), and returns actions with delays
    - Set `ghosted` and create the `ghosted` Moment at the ghosting trigger; set `money_requested`, send a `money_ask` line, and create the `money_requested` Moment; create no Bot Messages on a ghosted Match; at most one Moment per type per Match; exclude Partner_Chat messages from history
    - _Requirements: 6.8, 7.1, 7.6, 7.8, 8.1, 8.2, 8.4, 8.5, 8.6, 8.9, 10.4_

  - [x] 4.8 [Dev B] Implement the bot chat WebSocket and history endpoint
    - `app/ws/hub.py` (connections by user ID), `app/ws/bot_chat.py`, and `routers/bot_chat_ws.py`: `/ws/bot-chat/{match_id}` and `GET /matches/{id}/messages`
    - Reject empty and over-500-character messages and messages for a Match the user does not own; send a typing indicator, then deliver the reply after the decided delay times the Session Speed_Multiplier using asyncio tasks
    - _Requirements: 7.1, 7.3, 7.9, 7.10, 7.11, 11.3, 12.7_

  - [x] 4.9 [Dev B] Implement overdue-reply recovery
    - In `bot_chat.py` add `recover_overdue(match)` comparing `last_user_message_at` with the last Bot Message: send the overdue reply when the delay has passed, or treat a decided silence as ghosting
    - Call it from the history endpoint in `routers/bot_chat_ws.py` when a chat is opened
    - _Requirements: 12.4, 12.5, 12.6_

  - [ ]* 4.10 [Dev B] Write property test for idempotent seeding
    - **Property 8: Persona seeding is idempotent**
    - **Validates: Requirements 4.1, 4.2, 4.7, 4.8**

  - [ ]* 4.11 [Dev B] Write property test for deterministic bot decisions
    - **Property 5: Deterministic bot decisions**
    - **Validates: Requirements 7.4, 7.5**

  - [ ]* 4.12 [Dev B] Write property test for final ghosting
    - **Property 4: Ghosting is final**
    - **Validates: Requirements 8.1, 8.2**

  - [ ]* 4.13 [Dev B] Write property test for the Catfish money-request trigger
    - **Property 9: Catfish money-request trigger**
    - **Validates: Requirements 8.4, 8.5, 8.6**

  - [ ]* 4.14 [Dev B] Write property test for Dry Texter replies
    - **Property 10: Dry Texter replies**
    - **Validates: Requirements 8.7, 15.5**

  - [ ]* 4.15 [Dev B] Write property test for scripted replies and agent fallback
    - **Property 11: Scripted replies and agent fallback**
    - **Validates: Requirements 9.8, 15.1, 15.2, 15.3, 15.4, 15.6, 15.8**

  - [ ]* 4.16 [Dev B] Write unit tests for seeder errors
    - Missing file, under-18 persona, missing script key, empty or over-long line
    - _Requirements: 4.5, 4.6, 4.9, 4.10_

  - [x] 4.17 [Dev B] Add the `agent_run` log table and unmatched status
    - `models.py`: `AgentRun` table (run id, match, session, bot, persona, archetype, model, turn count, user message, action, final text, tool calls JSON, fallback flag, error, tokens, latency); `Match.status` also takes `unmatched`; `moment_type` also takes `unmatched`
    - `bot_chat.py`: apply agent decisions (message, money ask, ghost, unmatch) with their Moments and state; add the `agent_run` row in the same transaction; do not run the agent on a ghosted or unmatched Match
    - _Requirements: 8.10, 8.11, 8.12, 9.8, 16.1, 16.2, 17.1, 17.2, 17.5_
  - [x] 4.18 [Dev B] Add tracing
    - `agents/tracing.py`: register Phoenix and the OpenInference instrumentor only when `PHOENIX_COLLECTOR_ENDPOINT` is set, otherwise disable SDK tracing; one session per match, `metadata.run_id` equal to `agent_run.run_id`
    - _Requirements: 17.3, 17.4, 17.5_
  - [x] 4.19 [Dev B] Handle unmatched matches in the UI
    - Matches list tag, closed chat (form hidden once the `unmatched` Moment is due, no WebSocket reconnect), WebSocket rejects new messages, history endpoint reports `unmatched`, excerpt sharing still works
    - _Requirements: 16.3, 16.4, 16.5, 16.6_
  - [x] 4.20 [Dev B] Write tests for the agent
    - Schema, guardrail, permission, one-ask tests; Bot Chat Engine tests with a faked agent run for each decision type and for the fallback; unmatched UI tests. No network calls
    - _Requirements: 9.2, 9.3, 9.4, 9.5, 9.6, 9.8, 16.1, 16.2, 16.3, 16.4, 17.1, 18.4_
  - [x] 4.21 [Dev B] Add the Promptfoo red-team suite
    - `promptfoo/`: Python provider that runs one real agent turn, 18 adversarial cases, `run.sh`; keep it out of `pytest`; all cases pass with `--repeat 3`
    - Add ruff, mypy, and pre-commit for `app/agents/` and the agent tests; add `scripts/agent_smoke.py`
    - _Requirements: 18.1, 18.2, 18.3, 9.11, 9.12_
  - [x] 4.22 [Dev B] Time-aware replies
    - `agents/clock.py`; `chat.js` sends the browser timezone; `TurnInput.local_time`; prompt rule; tests
    - _Requirements: 9.15_
  - [x] 4.23 [Dev B] Persona photos and photo carousel
    - `scripts/generate_avatars.py` shot list; 12 personas generated; serializer lists photos; swipe-card carousel; portrait on match screen, matches list and chat
    - _Requirements: 4.4_
  - [x] 4.24 [Dev B] Hosting with a site password
    - Password gate middleware and login page, `Secure` cookies, Dockerfile, `fly.toml`, deploy notes; deployed as Fly app `soulmatch`
    - _Requirements: 19.1, 19.2, 19.3, 19.4, 19.5, 19.6, 19.7_
- [x] 5. Integration (both developers)
  - [x] 5.1 [Both] Wire the chat page to the bot chat WebSocket
    - `app/static/js/bot_chat.js` and `chat.html`: connect to `/ws/bot-chat/{match_id}`, send messages that reach `handle_user_message`, show typing indicator, replies, Moments, and "Delivered" then "Read" on ghosted Matches; load history on connect and reconnect
    - _Requirements: 7.1, 7.3, 8.3, 8.8, 12.7_

  - [x] 5.2 [Both] Confirm all routers and nav links are wired in `main.py`
    - Check every router and WebSocket route is mounted, startup seeds personas once, and `swipe` calls `bot_chat.on_match` so the opener appears after "It's a match!"
    - _Requirements: 6.8, 6.9, 7.8, 13.1, 14.3, 14.4_

  - [ ]* 5.3 [Both] Write end-to-end integration test
    - Create Session, join, swipe, instant match, scripted bot chat (Catfish money ask, Ghoster silence, Dry Texter stock reply), partner chat and excerpt share; a second run in `agent` mode with the agent run mocked
    - _Requirements: 1.1, 2.1, 6.2, 7.1, 8.1, 8.4, 8.7, 10.6, 15.1, 15.7, 9.1_

  - [x] 5.4 [Both] Update README
    - Setup, `.env` keys including `REPLY_MODE`, run command (`uvicorn app.main:app`), and demo steps for two browsers
    - _Requirements: 14.1, 14.3, 14.5_

- [x] 6. Final checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for a faster MVP
- Requirement numbers refer to acceptance criteria in requirements.md
- Property tests validate the 12 correctness properties in design.md. Dev A covers 1, 2, 3, 6, 7 and Dev B covers 4, 5, 8, 9, 10, 11, 12
- After shared setup, Dev A and Dev B only edit files they own, so the tracks can run in parallel without merge conflicts
- Partner chat uses its own connection map (`ws/partner_hub.py`) so it does not touch Dev B's `ws/hub.py`

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1"] },
    { "id": 1, "tasks": ["1.2"] },
    { "id": 2, "tasks": ["1.3", "1.4"] },
    { "id": 3, "tasks": ["2"] },
    { "id": 4, "tasks": ["3.1", "3.2", "3.3", "3.4", "4.1", "4.3", "4.4", "4.5"] },
    { "id": 5, "tasks": ["3.5", "3.8", "3.10", "3.11", "3.12", "3.13", "3.15", "4.2", "4.6", "4.7", "4.11", "4.14"] },
    { "id": 6, "tasks": ["3.6", "3.14", "4.8", "4.10", "4.12", "4.13", "4.15", "4.16"] },
    { "id": 7, "tasks": ["3.7", "3.9", "4.9", "4.17"] },
    { "id": 8, "tasks": ["5.1", "5.2", "4.18", "4.19"] },
    { "id": 9, "tasks": ["5.3", "5.4", "4.20", "4.21"] },
    { "id": 10, "tasks": ["6"] }
  ]
}
```
