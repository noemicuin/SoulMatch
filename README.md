# SoulMatch

A fake dating app for couples. Two partners join one session, swipe on simulated personas, chat with the ones they match, and chat with each other. All profiles are simulated AI characters, and chats can include scam-like behaviour (ghosting, money requests) so couples can talk about it together.

## Quick start: open the app and try it
You need Python 3.11 or newer. `OPENAI_API_KEY` must be set in your shell for agent mode. Check with `echo ${OPENAI_API_KEY:0:7}`, which should print the start of a key. Without a key the app still works in scripted mode.
```bash
# 1. one-time setup
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# put a random cookie secret in .env (any long random string works)
sed -i '' "s/COOKIE_SECRET=change-me/COOKIE_SECRET=$(python -c 'import secrets;print(secrets.token_hex(24))')/" .env   # macOS; on Linux drop the '' after -i

# 2. start the app
uvicorn app.main:app --reload
```
Open http://127.0.0.1:8000. The database (`data/soulmatch.db`) and the 36 personas are created on first start. To reset everything, stop the app and delete `data/soulmatch.db`.
Agent mode is on when `OPENAI_API_KEY` is set. Force the offline scripted replies with `REPLY_MODE=scripted` in `.env`.

### Try it with two people
The user is identified by a signed cookie, so use two different browsers (or one normal and one private window).
1. **Browser A**: tick the 18+ and simulated-AI boxes, fill in a profile, choose "Start a session" and submit. A join code appears.
2. **Browser B**: onboard the same way, choose "Join with a code" and enter the code.
3. Each of you opens **Browse** and swipes. Like several people. Only some personas like back, and those give "It's a match!".
4. Open a match from **Matches** and chat. Each persona is one of three types:
   - **Catfish** (great profile): warm and curious, then asks for money around message 4 to 7. Look for the "They asked you for money." marker.
   - **Ghoster** (medium profile): enthusiastic, then goes quiet. Your last message shows "Delivered", then "Read", with no reply, and a "You've been ghosted." marker.
   - **Dry Texter** (generic profile): one-word replies.
   Any of them can unmatch you if you are rude. A match that unmatched you stays in the list with an "Unmatched you" tag and the form is hidden.
5. Try asking to meet up or video call. The persona should reschedule, deflect or go quiet, never agree.
6. Open **Partner chat** in the top bar to talk to your partner, and use **Share** on a message to send an excerpt there.

Replies are delayed to feel real, but the delay is divided by `DEFAULT_SPEED_MULTIPLIER` (60 by default), so a 20 second delay takes under a second. Lower it in `.env` to see slower replies.

### See what the agent did
- Every agent run is a row in the `agent_run` table:
  ```bash
  sqlite3 data/soulmatch.db "select id, match_id, archetype, action, fallback_used, error, final_text from agent_run order by id desc limit 10"
  ```
  `fallback_used = 1` means the agent failed and a scripted line was sent. The `error` column says why.
- For a visual trace UI see **Traces** below.
- `python -m scripts.agent_smoke` runs a few real agent turns in the terminal with no web app.

## Profile photos
Twelve personas (four per type) have AI-generated photos under `app/static/avatars/<display name>/1.jpg, 2.jpg, ...`. The others show their initial until photos are generated. Swipe cards let you flick through a persona's photos. The folder uses the public display name, never the persona id, because the id reveals the type and the path is sent to browsers.
The shots follow dating-app tropes: a stunning model shot and travel or activity shots for Catfish, ordinary phone photos and group photos for Ghoster, and low-effort fish, mirror, car and sunglasses photos for Dry Texter, across a spread of ethnicities and regions. Everyone is a fictional adult and fully clothed. Photos after the first are edits of the first, so the same face appears in each.
```bash
COOKIE_SECRET=x python -m scripts.generate_avatars --dry-run                 # show the shot list and prompts
COOKIE_SECRET=x python -m scripts.generate_avatars --only catfish-lucas      # make one persona's photos (paid)
```
The shot list for all 36 personas is in `scripts/generate_avatars.py`. Making all 91 photos costs about $4 to $5. After generating, set the persona's `avatar` in `data/personas.json` to `avatars/<name>/1.jpg` and restart the app.

## Deploy to Fly.io
The app runs as one always-on Fly Machine with a 1 GB volume for the SQLite file. Everything sits behind a site-wide password (`SITE_PASSWORD`), covering pages, photos and the chat sockets. Startup fails if the password is missing, because `fly.toml` sets `REQUIRE_SITE_PASSWORD=true`.
```bash
brew install flyctl && fly auth login                  # once
fly apps create soulmatch --org personal                # once; change the name in fly.toml if taken
fly volumes create soulmatch_data --size 1 --region iad -a soulmatch
printf 'COOKIE_SECRET=%s\nSITE_PASSWORD=%s\n' "$(python3 -c 'import secrets;print(secrets.token_hex(32))')" "choose-a-password" | fly secrets import --stage -a soulmatch
fly deploy --ha=false                                  # from this folder; no GitHub link needed
```
Add the OpenAI key last. Without it the app runs in scripted mode. Type it into the prompt so it stays out of shell history, and use a dedicated key with a spending limit:
```bash
read -s KEY; fly secrets set OPENAI_API_KEY="$KEY" -a soulmatch; unset KEY
```
Useful commands: `fly status -a soulmatch`, `fly logs -a soulmatch`, `fly secrets set SITE_PASSWORD=... -a soulmatch` (changing it logs everyone out), `fly ssh console -a soulmatch`. Keep it to one machine: delayed replies and chat connections live in memory. Cost is about $3.85 a month (512 MB machine plus the volume), covered by the Free plan's $5 monthly credit once a card is on the personal org.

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
