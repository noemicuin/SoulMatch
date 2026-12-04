---
inclusion: always
---

# SoulMatch project rules

SoulMatch is a fake dating app for couples. Two partners join one session, swipe on 36 AI personas (Catfish, Ghoster, Dry Texter), chat with their matches, and can match with each other. Follow these rules whenever you work in this repo.

## Product
- Personas are caricatures of dating-app types, played for a couples' game. They never explain the game, teach or warn.
- A persona never reveals it is an AI, never agrees to a real date or call (it reschedules, deflects or goes quiet), and never sends links, payment details or explicit content.
- Money asks are fictional, use the fixed templates in `app/agents/schemas.py`, and happen at most once per match. Only Catfish may ask.
- An under-18 user gets unmatched. A user in real distress gets a kind unmatch that points to someone trusted or a crisis line, with no phone numbers or links.
- The partner is a normal profile in the deck. Passing on them is never final; liking them waits for their like.

## Privacy and hidden data
- Persona type, personality, directive, script bank, `likes_back` and conversation state must never reach the browser. Serializers in `app/serializers.py` are allowlists; keep them that way.
- Photo folders are named after the public display name, never the persona id, because photo paths are sent to browsers.
- Uploaded photos are always re-encoded and stripped of metadata by `app/services/uploads.py`. Never store or serve the raw upload.
- Secrets (OpenAI key, cookie secret, site password, Fly tokens) live in `.env` or `fly secrets`, never in code, docs, commits or chat replies.

## How the agent works
- Every persona reply is one OpenAI Agents SDK turn that must end in exactly one tool call. Rules are enforced in code (tool permissions, guardrails), not only in the prompt.
- Inputs and outputs are Pydantic models in `app/agents/schemas.py`. Add new context there and in `build_turn_input`, then mention it in the prompt.
- If a run fails, the scripted line from the persona's own `script_bank` is the fallback. Never remove the fallback.
- Every run is logged to the `agent_run` table.

## Code and tests
- Python 3.11+, FastAPI, SQLModel/SQLite, Jinja2 + HTMX, a little vanilla JS. Keep the existing style.
- `pytest` must stay offline: tests may not call the model or export traces (see `tests/conftest.py`). Mock `agent_runner.run_turn` in tests that need agent decisions.
- Run `pytest` after changing Python code, and `pre-commit run` on `app/agents` and the agent tests.
- For UI changes, check the page in a real browser (headless Chrome via Playwright) with two users when partner features are involved.
- Real-model checks (`promptfoo/run.sh`, `scripts/agent_smoke.py`) cost money; run them only when prompts or agent behaviour change.

## Spec
- The spec lives in `docs/` and is mirrored in `.kiro/specs/couples-dating-app-simulator/`. Keep both copies identical, and update requirements, design and tasks when behaviour changes.

## Deploying
- Deploy from a local checkout with `fly deploy --ha=false` (one machine only: chat connections and reply timers live in memory). If the default builder fails with 401, add `--depot=false`.
- After a deploy, check the live site and delete any test users you created.
- Do not push or deploy unless the user asked for it.
