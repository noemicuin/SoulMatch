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

- `scripted` (default): replies come from built-in scripts. No API key or network needed.
- `llm`: replies come from OpenAI. Set `LLM_API_KEY` (and optionally `LLM_MODEL`). If the key is missing or a call fails or times out, the app falls back to scripted replies.

`DEFAULT_SPEED_MULTIPLIER` shortens the bots' reply delays (higher is faster).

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
  llm/                            LLM client and prompts
  ws/                             WebSocket hubs
  templates/, static/             Jinja2 pages, HTMX, CSS and JS
data/                             SQLite database and persona seed file
tests/                            pytest suite
docs/                             spec
```

## Docs

- [docs/](docs/): requirements, design and tasks
- [docs/NEXT_STEPS.md](docs/NEXT_STEPS.md): current state and planned changes
