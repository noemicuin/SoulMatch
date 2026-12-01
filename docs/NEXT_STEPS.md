# Progress and next steps

## Current state
The MVP works end to end and runs live on Fly.io behind a site password. `pytest` runs 138 offline tests in a few seconds.

What works:
- **Sessions:** create and join with a join code and a signed cookie, two players per session.
- **Feed:** profiles, a gender-only feed with a stable shuffle, and a Tinder-style instant match on like.
- **Personas:** 36 personas (12 Catfish, 12 Ghoster, 12 Dry Texter) are seeded into the User table.
- **Bot chat:** runs over a WebSocket (`/ws/bot-chat/{match_id}`), and a persona agent answers each user message (see below).
  - Scripted lines are used when there is no key or a run fails.
  - Replies are delayed, with randomised timing. Overdue replies are recovered on startup and when history loads.
- **Partner chat:** runs over a WebSocket (`/ws/partner`), with history and sharing of a bot-chat excerpt.
- **Pages:** onboarding, welcome/join code, browse (with photo carousel), match screen, matches list, chat and partner chat.

## Dev B: persona agent (done, needs review)
Built with the OpenAI Agents SDK in `app/agents/` (schemas, tools, prompts, characters, guardrails, clock, runner, tracing).
- **Data contract:** structured input (`TurnInput`) and structured output (`TurnDecision`, a discriminated union) are Pydantic models.
- **Tools by type:**
  - Catfish: `send_message`, `ask_for_money`, `unmatch`.
  - Ghoster: `send_message`, `ghost`, `unmatch`.
  - Dry Texter: `send_message`, `unmatch`.
- **Money asks:** they use fixed templates (scenario and amount), so the wording can be tracked.
- **Ghost and unmatch:**
  - Ghost sets `Match.ghosted`, and the agent is not called again.
  - Unmatch sets `Match.status = "unmatched"`. The chat stays readable, the form hides, and the match is tagged "Unmatched you".
- **Prompt rules:**
  - The persona plays its type as a caricature and never explains, teaches or warns.
  - It never agrees to meet or call. It reschedules, deflects or goes quiet.
  - It unmatches an under-18 user.
  - It drops the act and unmatches kindly if the user is in distress.
- **Time-aware replies:** the browser sends its timezone with each message. The server checks the name and passes local time (for example "Tuesday 9:42 PM (late night, midweek)") in `TurnInput.local_time`.
- **Logging:** every run is a row in the `agent_run` table. Phoenix tracing is optional and local.
- **Testing:**
  - The Promptfoo red-team suite in `promptfoo/` has 18 cases, and all passed at `--repeat 3`.
  - ruff, mypy and pre-commit run on the agent code.

## Hosting
- **App:** Fly.io app `soulmatch` in the personal org, region `iad`. It is one always-on 512 MB machine with a 1 GB volume for SQLite.
- **Password gate:** `SITE_PASSWORD` gates every page, static file, photo and WebSocket. It limits login attempts, and cookies are marked `Secure`. `REQUIRE_SITE_PASSWORD` makes startup fail without a password.
- **Secrets:** `COOKIE_SECRET`, `SITE_PASSWORD` and `OPENAI_API_KEY` are Fly secrets, never in the repo.
- **Deploy:** run `fly deploy --ha=false` from a local checkout. The README has the full steps.

## Photos
12 of 36 personas have AI-generated photos (32 images, made with `scripts/generate_avatars.py`). The first photo also shows as the small portrait on the match screen, the matches list and the chat header.

## Still to do
- **Photos:** generate the other 24 personas' photos (about $3 to $4), then set their `avatar` in `data/personas.json`. The OpenAI key in the local shell has no credits, so the generator needs a key with credits.
- **Design refresh:** the onboarding, browse and chat pages need a cleaner, sleeker look.
- **Deploy the latest code:** time-aware replies are not on the live site until the next `fly deploy --ha=false`.
- **Optional test tasks:** property and unit test tasks 3.10-3.15, 4.10-4.16 and 5.3 are still open.
- **Optional cleanup:** `behavior.py` is still the full scripted decision logic, now used only as the fallback, so it could be slimmed.
- **Optional:** tell the couple, not only the chat, when the agent unmatches for distress.

## Known issues
- `Message` has no `scheduled_at` / `delivered_at` / `read_status` columns. A reply's due time is stored in `created_at`.
- A Moment received live over the WebSocket has no id, so it can show twice if history reloads after a reconnect.
- Removed personas are not deleted from the database when the persona file changes. The seeder only upserts.
- The chat and partner chat JavaScript has only been tested by scripts, not clicked through in a browser.
