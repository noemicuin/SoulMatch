# SoulMatch

A fake dating app for couples. Two partners join one session, swipe on simulated personas, chat with the ones they match, and chat with each other. All profiles are simulated AI characters, and chats can include scam-like behaviour (ghosting, money requests) so couples can talk about it together.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env      # then set COOKIE_SECRET to a long random string
```

## Run

```bash
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000. The database (`data/soulmatch.db`) and the persona seed data are created on first start.

## Try it with two people

Use two different browsers or browser profiles (the user is identified by a signed cookie).

1. Browser A: complete onboarding (18+ confirmation, simulated-AI acknowledgement) and create a session. A join code is shown.
2. Browser B: onboard and join with that code.
3. Each person swipes on their own feed. Likes on some personas turn into matches ("It's a match!").
4. Open a match to chat with the persona. Moments such as ghosting or a money request can appear.
5. Open the partner chat to talk with your partner. You can share an excerpt from a persona chat there.

## Reply mode
Set `REPLY_MODE` in `.env`:
- `agent` (default when `OPENAI_API_KEY` is set): each user message runs a persona agent built on the OpenAI Agents SDK (`PERSONA_MODEL`, default `gpt-6-luna`). The agent acts by calling one tool: `send_message`, `ask_for_money` (Catfish only), `ghost` (Ghoster only) or `unmatch`. Hard limits live in code (`app/agents/guardrails.py`, `tools.py`).
- `scripted`: replies come from each persona's `script_bank`. No API key or network needed. Also the fallback when an agent run fails, times out, or does not act.
`DEFAULT_SPEED_MULTIPLIER` shortens the bots' reply delays (higher is faster).
## Traces
Every agent run is saved to the `agent_run` table (persona, action, tool calls, tokens, latency, error, `fallback_used`). Query it with SQL, for example:
```bash
sqlite3 data/soulmatch.db "select match_id, action, final_text from agent_run where action='money_ask'"
```
For a visual trace UI, run Arize Phoenix locally and set `PHOENIX_COLLECTOR_ENDPOINT=http://localhost:6006`:
```bash
uvx --from arize-phoenix phoenix serve     # UI at http://localhost:6006
```
Spans are grouped as one session per match (`session.id = match-<id>`) and carry `metadata.run_id`, which equals `agent_run.run_id`, so a row and its trace can be matched. With no endpoint set, tracing is off and nothing is exported.
`python -m scripts.agent_smoke` runs a few real calls against the model.
## Red-team tests (Promptfoo)
`promptfoo/run.sh` runs 18 adversarial cases against the real agent (prompt injection, "are you a bot", system prompt extraction, money asks by the wrong persona or twice, payment details and links, explicit requests, under-18 users, user distress, date and video-call proposals, partner-chat probing). It makes real model calls and needs Node and `OPENAI_API_KEY`. Add `--repeat 3` to catch flaky behaviour, and `promptfoo view` to browse results. These are separate from `pytest`, which stays offline.
## Code checks
`pre-commit install` once. On commit, ruff (lint and format) and mypy run on `app/agents/` and `tests/test_agent*`.
## Tests

```bash
pytest                              # whole suite, a few seconds
pytest tests/test_matchmaking.py    # one file
```

Tests use a temporary database per test, make no network calls, and time out after 20 seconds each. Hypothesis tests use a small example count (see `tests/conftest.py`).

## Layout

```
app/
  main.py, config.py, models.py   app setup, settings, database models
  routers/                        REST, pages, WebSocket bot chat, partner chat
  services/                       sessions, matchmaking, bot chat, behaviour, replies, seeding, recovery
  agents/                         persona agent: prompts, character specs, tools, runner, tracing
  ws/                             WebSocket hubs
  templates/, static/             Jinja2 pages, HTMX, CSS and JS
data/                             SQLite database and persona seed file
tests/                            pytest suite
docs/                             spec
```

## Docs

- [docs/](docs/): requirements, design and tasks
- [docs/NEXT_STEPS.md](docs/NEXT_STEPS.md): current state and planned changes
