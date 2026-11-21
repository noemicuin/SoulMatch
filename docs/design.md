# Design Document: Couples Dating App Simulator (SoulMatch)

## Overview

SoulMatch is a fake dating app for couples. Two partners each create a simple profile and join a shared "Couple" session. One partner creates the session and receives a join code. The other partner joins with that code. A session has exactly two real users.

Each partner then uses the app on their own device, in the Tinder style. They go through a feed of fake people one card at a time and swipe like or pass. There is no "who liked you" screen. A like on a persona who likes back becomes a match instantly, and the chat opens. All of the fake people are bots. By default their lines come from a pre-written script bank stored per persona, so the demo needs no live LLM calls. A config switch can turn on live LLM generation instead. The bots chat in character and behave like one of three familiar dating-app types: the Catfish (a dream profile that eventually asks for money), the Ghoster (enthusiastic, then silent), and the Dry Texter (one-word replies). The money request is purely fictional in-app behavior. The app never handles real payments and never collects any payment information.

The partners can also chat with each other in one private one-to-one chat, and can share a bot conversation excerpt into it to compare notes on who is having the better or worse "dating app experience". Bots never see the partner chat. A formal side-by-side comparison is tabled for later (see Deferred / Future Work).

The system is a Python monolith built for a hackathon: one web service, one SQLite database, and one external LLM API. It has no microservices and no queues.

**Stack (all Python)**

| Concern | Choice | Rationale |
|---|---|---|
| Web framework | FastAPI | Native WebSocket support, async, Pydantic validation |
| Realtime | FastAPI WebSockets | Used for both bot chat and partner chat, no extra broker |
| Database | SQLite via SQLModel | Zero setup, a single file, easy to reset between demos |
| Bot replies | Scripted line banks by default, optional LLM via `REPLY_MODE` | No live LLM calls or API key needed for the demo |
| LLM access (optional, llm mode only) | One client wrapper (OpenAI-compatible API, or Anthropic) | Keeps the model swappable, one place for prompts and timeouts |
| UI | Jinja2 templates plus HTMX, with a little vanilla JS for the WebSocket chat | All-Python, no frontend build |
| Config | pydantic-settings with `.env` | API keys stay out of code |
| Tooling | pip with `requirements.txt`, pytest | Fast setup |

## Architecture

```mermaid
graph TD
    subgraph Clients
        PA[Partner 1 browser]
        PB[Partner 2 browser]
    end

    subgraph SoulMatch FastAPI App
        UI[Web UI - Jinja2 and HTMX pages]
        API[REST routers]
        WS[WebSocket Hub]
        SESS[Session and Profile Service]
        MATCH[Matchmaking Service]
        BOT[Bot Chat Engine]
        BEH[Behavior Director]
        GEN[Reply Generator]
        DIR[Directive Compiler - llm mode only]
        LLM[LLM Client Wrapper - llm mode only]
    end

    subgraph Storage
        DB[(SQLite - bot User rows hold script banks)]
        PERS[Persona Bank - JSON seed file with script banks]
    end

    EXT[External LLM API - optional]

    PA --> UI
    PB --> UI
    PA <--> WS
    PB <--> WS
    UI --> API
    API --> SESS
    API --> MATCH
    WS --> BOT
    WS --> SESS
    BOT --> BEH
    BOT --> GEN
    GEN -->|default: pick scripted line| DB
    GEN -->|llm mode only| DIR
    DIR --> LLM
    GEN -.->|on LLM failure: scripted fallback| DB
    LLM --> EXT
    MATCH --> DB
    SESS --> DB
    BOT --> DB
    PERS -->|seeded at startup| DB
```

### Layering

- **Presentation**: Jinja2 pages for onboarding, the one-card-at-a-time swipe feed, the "It's a match!" screen, matches list, and chat. WebSocket channels for live chat.
- **Application services**: Plain Python service modules called by routers and the WebSocket hub.
- **Persistence**: SQLModel models over SQLite. The persona bank, including each persona's script bank, is a JSON file loaded into the database on startup.
- **External (optional)**: A single LLM provider behind one wrapper, used only when `REPLY_MODE` is `llm`.

### Primary User Flow

```mermaid
sequenceDiagram
    participant A as Partner A (creator)
    participant B as Partner B
    participant App as SoulMatch App
    participant Bot as Bot Chat Engine
    participant Gen as Reply Generator
    participant LLM as LLM API (llm mode only)

    A->>App: Create profile and create session
    App-->>A: Join code
    B->>App: Create profile and join with code
    App-->>A: Session active (two users)
    A->>App: Open feed
    App-->>A: Next unseen persona card (gender fit only)
    A->>App: Swipe like or pass on the card
    alt Pass, or like with likes_back false
        App-->>A: Nothing happens, next card shows
    else Like with likes_back true
        App->>App: Create matched Match row instantly
        App-->>A: It's a match! screen, chat opens
        Bot-->>A: Persona opener if its archetype opens first
    end
    A->>App: Send message in bot chat
    App->>Bot: Behavior Director picks the action for this turn
    Bot->>Gen: Generate reply for the action
    alt REPLY_MODE is scripted (default)
        Gen->>Gen: Pick line from persona script bank
    else REPLY_MODE is llm
        Gen->>LLM: Prompt from directive compiler
        LLM-->>Gen: Reply text, or failure or timeout
        Gen->>Gen: On failure, pick scripted line
    end
    Gen-->>Bot: Reply text
    Bot-->>A: Delayed reply, or ghosting
    A->>B: Partner chat message (or shared bot excerpt)
```

## Components and Interfaces

### Component 1: Session and Profile Service

**Purpose**: Creates the couple session, lets the partner join, and manages each real user's profile.

**Responsibilities**:
- Create a Session row with a short join code and register the creator as its first real user.
- Let exactly one partner join with the code. The session becomes active as soon as the second user joins. Joining a full or unknown-code session is rejected.
- Create, read, and update profiles (name, age, gender, looking-for, short bio, interests, optional avatar). Profile fields are columns on the User table. Age is a display field only and is not used for matching.
- Identify a user via a signed cookie containing the user ID. There is no password login.

**Interface (conceptual)**:
- `create_session(profile) -> Session + join_code`
- `join_session(join_code, profile) -> Session`

### Component 2: Persona Bank

**Purpose**: A fixed library of fake AI people used as candidates.

**Responsibilities**:
- Hold roughly 30 to 40 hand-written personas in a JSON seed file. At startup each persona is upserted as a bot User row (`kind` bot, no session).
- Each persona has display data (name, age for display, gender, looking-for, bio, avatar) and hidden bot data (personality, speaking style, archetype, `likes_back`, an agentic directive stored as JSON, and a script bank stored as JSON) in nullable bot-only columns on User.
- The **script bank** is a set of pre-written lines keyed by situation or action. Each key holds several lines so the bot can vary its replies. See Script Bank below.
- Cover all three archetypes so each user sees a spread of experiences.
- Each archetype also sets the quality of the persona's fake profile, so the profile hints at (but does not give away) the behavior.

**Behavior archetypes** (exactly three):

| Archetype | Profile quality | Description | Typical experience |
|---|---|---|---|
| Catfish | Great, attractive profile | Seems to carry the conversation and asks about your day, then asks for money or an investment | Joy at first, then woe |
| Ghoster | Medium profile | Chats enthusiastically, then stops replying | Middle |
| Dry Texter | Generic, minimal profile | One-word replies, sends everyone the same thing | Woe |

**Default agentic directive template per archetype** (stored as JSON on the persona, tunable per persona):

| Archetype | Default rules | Trigger |
|---|---|---|
| Catfish | Warm and curious: ask about the user's day, mirror their interests, compliment them | After several turns (for example 5 to 7), ask for money or an investment, then keep asking |
| Ghoster | Enthusiastic, longer replies, quick responses | After a set turn count, stop replying for good |
| Dry Texter | One-word replies, the same stock reply to every message, no questions | None, applies from the first message |

**Directive actions** (the only actions the Behavior Director can choose): reply warmly, reply enthusiastically, reply with one word or a stock line, ask for money, and stop replying. Date proposals, flirty tone, and unmatching are not used.

**Script bank** (JSON on each persona, keyed by situation or action):

| Key | Used when | Used by |
|---|---|---|
| `opener` | The bot messages first after a match | All archetypes that open first (for example a bare "hey" for Dry Texter, a warm curious line for Catfish) |
| `warm_reply` | Action is reply warmly | Catfish |
| `enthusiastic_reply` | Action is reply enthusiastically | Ghoster |
| `money_ask` | Action is ask for money | Catfish (initial ask and repeated asks) |
| `one_word_or_stock` | Action is reply with one word or a stock line | Dry Texter |
| `fallback` | No line is available for the action, or a generic safe reply is needed | All |

There is no key for stop replying, because that action sends no message.

Lines are short, texting-style, in the persona's voice, and never say the bot is an AI. Money-ask lines are fictional text only and never ask for real payment details.

**Example persona distribution** (about 36 personas): roughly 12 Catfish, 12 Ghoster, and 12 Dry Texter, with mixed genders so every user's looking-for has candidates of each type.

### Component 3: Matchmaking Service

**Purpose**: Builds each user's feed with a gender-only match and decides match outcomes instantly on each swipe.

**Responsibilities**:
- Build the feed by filtering the persona bank on gender (see Gender Matching and Instant Match). There is no score and no percentage.
- Serve the feed one card at a time. There is no "who liked you" list.
- When a user likes a persona, the match happens instantly if and only if the persona's seed data sets `likes_back` to true. The result is repeatable, with no randomness and no waiting.
- Record every swipe as a Match row (`status` passed, liked, or matched). A like with `likes_back` false stays `liked` and nothing is shown to the user.

**Interface (conceptual)**:
- `get_feed(user, limit) -> list[User]` (bot users only)
- `swipe(user, bot, direction) -> SwipeResult(matched: bool)`, where `matched` true triggers the "It's a match!" screen and opens the chat

### Component 4: Bot Chat Engine and Behavior Director

**Purpose**: Produces in-character replies, with behavior decided by code and the line text chosen by the Reply Generator (scripted by default).

**Responsibilities**:
- Pass the chosen action, persona, and conversation state to the Reply Generator. In llm mode the Reply Generator also receives the user's public profile and recent conversation.
- Keep per-conversation state on the Match row: mood, interest level (0 to 100), turn count, ghosted, and money-requested flags.
- Apply the bot's archetype and agentic directive to decide, on every user message: reply delay, whether to reply at all (ghosting trigger), the tone directive for the prompt, and whether it is time to ask for money (Catfish trigger).
- Choose exactly one directive action each turn (see Directive actions). This is the Behavior Director's job in both reply modes.
- Update interest level with a simple heuristic (message length, questions asked). The LLM is not used for this.
- Emit a **Moment** for notable outcomes (ghosted, money requested). A Moment is a Message row with channel `event`, shown as a chat marker.
- Never reveal inside a chat that the bot is an AI. The user knows it is fake, but the chat should feel real.

Keeping "when to ghost or ask for money" in code makes the demo predictable. The money request is fictional text only. The app has no payment feature and never asks for or stores real payment details.

### Component 5: Reply Generator

**Purpose**: Turns the Behavior Director's chosen action into the text of one bot message.

**Responsibilities**:
- Read the `REPLY_MODE` setting (`scripted` or `llm`, default `scripted`).
- **Scripted mode**: pick a line for the action from the persona's script bank and make no LLM call. The choice is deterministic: lines are taken in a fixed order by turn count, skipping lines already sent in this conversation where possible. When every line for the key has been used, it cycles from the start. Dry Texter deliberately repeats its stock line and is exempt from repeat avoidance.
- **LLM mode**: ask the Directive Compiler for a prompt, call the LLM Client, and return the text. On any failure or timeout, fall back to a scripted line chosen the same way as in scripted mode.
- If the bank has no line for the action, use the persona's `fallback` lines.

**Interface (conceptual)**:
- `generate_reply(persona, action, conversation_state, history) -> text`

### Component 6: Directive Compiler (llm mode only)

**Purpose**: Builds the LLM prompt from persona data, the user's public profile, the recent conversation, and a short directive for the current turn. It is not called in scripted mode.

### Component 7: LLM Client Wrapper (llm mode only)

**Purpose**: A single gateway to the LLM provider.

**Responsibilities**:
- Send a system prompt plus message history and return text, with a timeout and a capped response length.
- Signal failure or timeout to the Reply Generator, which then uses a scripted line, so a demo never breaks.
- Never be constructed or called when `REPLY_MODE` is `scripted`.

### Component 8: WebSocket Hub

**Purpose**: Realtime delivery for bot chat and the partner chat.

**Responsibilities**:
- Maintain connections keyed by user ID.
- **Bot chat**: receive the user's message, hand it to the Bot Chat Engine, and push the reply after its delay, with a typing indicator while pending. Delays apply in both reply modes.
- **Partner chat**: receive a message from one partner, verify both users belong to the same session, store it as a Message row with channel `partner`, and deliver it only to the other partner.

Delayed bot replies are scheduled with `asyncio` tasks inside the app process.

## Gender Matching and Instant Match

The feed is built by filtering on gender only, with no scoring and no LLM call. There is no age or location filtering.

| Step | Rule |
|---|---|
| Gender fit | The persona's gender fits the user's `looking_for`. If the persona has a `looking_for` value, the user's gender must also fit it |
| Exclusion | Bots the user already has a Match row for in the current session are removed |
| Ordering | A deterministic shuffle seeded by the user ID and session ID |

**Tinder-style instant matching**:
- The user goes through the feed one card at a time and swipes like or pass.
- On like, if the persona's fixed `likes_back` flag is true, the match happens instantly. The user sees an "It's a match!" screen and the chat opens.
- On like with `likes_back` false, nothing is shown and the next card appears. On pass, the next card appears.
- There is no "who liked you" screen and no waiting. Every outcome appears in the feed itself.

Interest tags and age are shown on persona cards for browsing only. The match rule does not predict conversation quality. The archetype drives that, so a persona that fits the gender rule can still ghost.

## Data Models

The database has exactly four tables: User, Match, Message, and Session. Real users and bots share the User table. Swipes, matches, and conversation state share the Match table. Bot chat, partner chat, and Moments share the Message table.

```mermaid
erDiagram
    SESSION ||--o{ USER : "has two real users"
    SESSION ||--o{ MATCH : scopes
    USER ||--o{ MATCH : "swipes as real user"
    USER ||--o{ MATCH : "receives as bot"
    MATCH ||--o{ MESSAGE : "bot chat and moments"
    SESSION ||--o{ MESSAGE : "partner chat"
    USER ||--o{ MESSAGE : sends
```

### Tables

**User** (real users and bot personas)
- Identity: `id`, `kind` (real or bot), `display_name`, `created_at`
- Profile (both kinds): `age` (display only), `gender`, `looking_for`, `bio`, `interests` (JSON list), `avatar`
- Real users only (null for bots): `session_id`, `role` (creator or partner)
- Bot-only, nullable (hidden, never returned to clients): `personality`, `speaking_style`, `archetype`, `likes_back` (boolean, fixed in the seed), `agentic_directive` (JSON), `script_bank` (JSON map from action or situation key to a list of lines, seeded from the persona file)

**Match** (one row per real user and bot pair; records the swipe, the match, and the conversation state)
- References: `id`, `session_id`, `user_id` (real user), `bot_id` (bot User)
- Swipe and match: `status` (passed, liked, matched), `swiped_at`, `matched_at`
- Conversation state (null until matched): `mood`, `interest_level`, `turn_count`, `ghosted`, `money_requested`, `last_user_message_at`

**Message** (bot chat, partner chat, and Moments)
- `id`, `channel` (bot, partner, or event), `sender_id` (null for events), `match_id` (bot and event channels), `session_id` (partner channel), `text`, `created_at`
- `is_shared_excerpt` (boolean, partner channel only, true when a bot chat excerpt is shared to the partner)
- `moment_type` (event channel only: ghosted, money_requested)

**Session** (the couple)
- `id`, `join_code`, `status` (open, active), `speed_multiplier`, `created_at`

**Validation rules**:
- A session has at most two real users and becomes active only when it has exactly two. Joining a full session or with an unknown code is rejected.
- A real user belongs to exactly one session. Bots never have a `session_id`.
- Each (`user_id`, `bot_id`) pair has at most one Match row, so a user swipes on a bot at most once.
- A partner Message is between the two real users of its session. The recipient is implicitly the other partner.
- Message text is trimmed and limited in length (for example 500 characters).
- Age is 18 or older for all users, including bots.
- Every bot's `script_bank` has at least one line for each key its archetype uses (Catfish: `opener`, `warm_reply`, `money_ask`, `fallback`. Ghoster: `opener`, `enthusiastic_reply`, `fallback`. Dry Texter: `opener`, `one_word_or_stock`, `fallback`). Lines are non-empty and within the message length limit.

## API Surface (overview)

| Area | Endpoints (REST unless noted) |
|---|---|
| Session | `POST /sessions` (create, returns join code), `POST /sessions/join` |
| Profile | `GET/PUT /profile` |
| Feed and swipes | `GET /feed` (next cards, gender fit only), `POST /swipes` (returns whether it matched instantly) |
| Matches | `GET /matches`, `GET /matches/{id}/messages` |
| Bot chat | WebSocket `/ws/bot-chat/{match_id}` |
| Partner chat | WebSocket `/ws/partner`, `GET /partner/history`, `POST /partner/share-excerpt` |

## Suggested Project Layout

```
SoulMatch/
  app/
    main.py            # FastAPI app, routers, startup seeding
    config.py          # includes REPLY_MODE (scripted | llm)
    models.py          # SQLModel tables: User, Match, Message, Session
    routers/           # session, profile, feed, matches, chat
    services/          # session, matchmaking, bot_chat, behavior, reply_generator
    llm/               # client wrapper, directive compiler (llm mode only)
    ws/                # connection hub
    templates/         # Jinja2 pages
    static/            # CSS, small JS for chat
  data/
    personas.json      # persona bank with script banks, seeds bot User rows
  tests/
  requirements.txt
  README.md
```

## Bot Chat Approach

1. **Reply modes**: `REPLY_MODE` is `scripted` (default) or `llm`. In scripted mode the Reply Generator picks a line from the persona's script bank. In llm mode the Directive Compiler builds a prompt with the persona's identity, personality, speaking style, and the directive for the current turn, plus a short summary of the user's public profile and the last 10 or so messages. Style rules: short texting-style replies, stay in character.
2. **Behavior first, text second**: The Behavior Director decides the action, delay, and ghosting in both modes. The Reply Generator only supplies the text, either a scripted line or LLM output.
3. **Ghosting and delays**: A ghoster stops replying after its trigger point, and the UI shows "Delivered" then "Read" with no reply. Delays are scaled by `speed_multiplier` so a "3 hour" wait takes a few seconds in a demo.
4. **Opening moves**: Some personas message first after the instant match, using their `opener` lines (for example a bare "hey" from a Dry Texter, or a warm, curious opener from a Catfish).
5. **Safety**: The system prompt keeps bots non-explicit and respectful. Users are told up front that all matches are simulated AI personas.

## Partner Chat

- One private chat between the two partners, shown as a side panel or tab. It uses the same WebSocket hub.
- Messages are stored, so history survives reloads.
- Quick-share: a partner can share a bot conversation excerpt into the partner chat ("Look at this one!").
- Only the two partners can read it. Bots never see it.

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system, essentially a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Deterministic like-back

For any real user and any bot, a like produces a matched Match row immediately, in the same request, if and only if the bot's `likes_back` is true. Repeating the same like on the same data gives the same result.

**Validates: Requirements 6.2, 6.3, 6.4, 6.10**

### Property 2: Feed validity and stable order

For any real user, the feed contains no bot the user already has a Match row for, every bot's gender fits the user's `looking_for` (and the user's gender fits the bot's `looking_for` when that field exists), the feed size does not exceed the limit, and the order is identical on every request with unchanged data.

**Validates: Requirements 5.1, 5.2, 5.3, 5.4, 5.5**

### Property 3: Two-user session

For any sequence of create and join operations, a session never has more than two real users, and its status is active if and only if it has exactly two real users.

**Validates: Requirements 2.1, 2.5, 2.6**

### Property 4: Ghosting is final

For any Match with `ghosted` true and any sequence of later user messages, no bot Message is created after the ghost point.

**Validates: Requirements 8.1, 8.2**

### Property 5: Deterministic bot decisions

For any persona directive, conversation state, and user message, the Behavior Director returns the same decision (action, delay, reply or not, ask for money) on every call, and the decision does not depend on LLM output or on `REPLY_MODE`.

**Validates: Requirements 7.4, 7.5**

### Property 6: Hidden persona data

For any user-facing response that includes a bot or a match, no bot-only User column (archetype, personality, speaking style, agentic directive, `likes_back`) and no Match conversation state is present.

**Validates: Requirements 11.1, 11.2**

### Property 7: Partner chat privacy

For any partner-channel Message, delivery targets only the two real users of the owning session, and the message never appears in any bot prompt or bot reply.

**Validates: Requirements 10.3, 10.4**

### Property 8: Persona seeding is idempotent

For any valid persona bank, running the seeder once or any number of times yields the same set of bot rows, each with no `session_id`.

**Validates: Requirements 4.1, 4.2, 4.7, 4.8**

### Property 9: Catfish money-request trigger

For any Catfish conversation, no money request occurs before the directive's trigger turn, and once the trigger turn is reached the next bot reply asks for money. No real payment information is requested or stored at any point.

**Validates: Requirements 8.4, 8.5, 8.6**

### Property 10: Dry Texter replies

For any Dry Texter conversation and any user message, the bot reply is a single word or the persona's stock line, and replies to different messages are identical.

**Validates: Requirements 8.7, 15.5**

### Property 11: Scripted replies and LLM fallback

For any persona and conversation in scripted mode, no LLM call is made and every bot message text is a line from that persona's own script bank. For any persona and conversation in llm mode, if the LLM fails or times out, the bot message is still a line from that persona's script bank. For the same persona, action, and conversation state, the scripted line chosen is the same on every call, and for non-Dry-Texter personas it does not repeat a line already sent while unused lines remain for that key.

**Validates: Requirements 9.4, 15.1, 15.2, 15.3, 15.4, 15.6, 15.8**

## Error Handling

- **LLM failure or timeout (llm mode only)**: Retry once, then send a scripted line from the persona's script bank for the chosen action (or its `fallback` lines). The conversation continues and the failure is logged. Scripted mode has no LLM failure path.
- **Missing or exhausted script lines**: If the bank has no line for the action, use `fallback`. If all lines for a key are used, cycle from the start. Seeding validation prevents an empty required key.
- **Invalid or full join code**: Show a clear error and change no state.
- **Partner disconnects**: Messages are stored. On reconnect the client loads history.
- **Restart during pending bot replies**: Pending in-memory replies are lost. On the next chat open, the Behavior Director compares `last_user_message_at` to the last bot message and either sends the overdue reply or treats the silence as ghosting.
- **Persona bank missing or invalid**: Fail fast at startup with a descriptive error. This includes any persona missing script lines for an action its archetype uses.
- **llm mode without an API key**: Fall back to scripted mode with a logged warning.

## Testing Strategy

### Unit Testing

- Gender matching: known profiles and personas give the expected feed, including looking-for fit on both sides, seen-persona exclusion, and the seeded shuffle order.
- Like-back rule: `likes_back` true always matches instantly, false never does and shows nothing.
- Reply Generator: scripted mode picks deterministic, non-repeating lines per action (Dry Texter repeats), makes no LLM call, and uses `fallback` when a key is missing. In llm mode with a failing fake client, it returns a scripted line.
- Behavior Director: each of the three archetypes produces the expected delay, ghosting, money request, or one-word reply across scripted turns.
- Persona bank: every persona has one of the three archetypes, and its profile quality matches the archetype (great, medium, or generic).
- Session service: create, join, rejection of a third user, and activation at two users.
- Seeding: loading the persona file is idempotent and never creates a bot with a `session_id`. A persona missing lines for an action its archetype uses is rejected.
- The LLM client is mocked with a fake that returns deterministic text, or raises to test fallback. Tests run in scripted mode by default and need no API key.

### Property-Based Testing

Use Hypothesis to check Properties 1 to 11: like-back determinism, feed validity and stable order, the two-user session limit, ghosting finality, deterministic Behavior Director decisions, the Catfish money-request trigger, Dry Texter replies, hidden persona data, partner chat privacy, idempotent seeding, and scripted replies with LLM fallback. Run each property for at least 100 examples and tag it with `Feature: couples-dating-app-simulator, Property N`.

### Integration Testing

FastAPI `TestClient` and a WebSocket test client cover the flow: create session, join, swipe, instant match, bot chat in scripted mode, and partner chat. A second run uses llm mode with a mocked LLM. One optional manual smoke test uses the real LLM.

## Security and Performance Notes

- API keys come from environment variables and are never committed. Scripted mode (the default) needs no key.
- Users are identified by a signed cookie with no passwords, which is acceptable for a demo.
- Inputs are validated with Pydantic, message length is limited, and templates auto-escape output.
- Hidden persona fields stay server-side only. Users confirm they are 18 or older.
- Load is a handful of concurrent couples, so SQLite and one process are enough. Scripted replies are a database read. In llm mode, a small fast model and a capped output length are enough.

## Deferred / Future Work

- **Poly and group sessions**: Support more than two real users per session (a configurable group size, joining by several members, and group membership rules). This is tabled to keep the first version at two players. Any chat among more than two members would be a further decision.
- **End-of-session experience comparison**: Side-by-side per-partner stats, awards, and an optional LLM recap. The Match and Message data already stored (swipes, conversation state, Moments) will support it when it is picked up.

## Dependencies

- Python 3.11 or newer
- `fastapi`, `uvicorn` (with WebSocket support)
- `sqlmodel`, SQLite
- `jinja2`, HTMX (served as a static file)
- `pydantic-settings`, `python-dotenv`, `itsdangerous`
- LLM SDK (`openai` or `anthropic`), selected by configuration and used only when `REPLY_MODE` is `llm`
- Testing: `pytest`, `pytest-asyncio`, `httpx`, `hypothesis`

## Key Design Decisions

| Decision | Chosen | Alternative | Reason |
|---|---|---|---|
| Framework | FastAPI | Flask, Django | Built-in async and WebSockets |
| UI | Jinja2 and HTMX | React front end | All-Python and fast to build |
| Database | SQLite | Postgres | Zero setup, easy reset |
| Delayed replies | In-process asyncio tasks | Celery, Redis | No extra infrastructure |
| Ghosting and action logic | Code-driven Behavior Director in both reply modes | LLM decides | Predictable demos |
| Feed building | Gender-only filter with deterministic shuffle | Age and location filters, compatibility score, embeddings | Minimal, simple, and explainable |
| Mutual match | Instant on like, from fixed `likes_back` column, Tinder-style feed with no "who liked you" screen | Probability, or a likes-you queue with waiting | Repeatable demos and no extra screens |
| Bot reply text | Scripted line bank per persona, optional LLM via `REPLY_MODE` (default scripted) | LLM only | No live LLM calls during the demo, predictable and free |
| Script bank storage | JSON column on the bot User row, seeded from the persona file | Separate table | Keeps the four-table schema |
| LLM failure | Fall back to a scripted line | Canned archetype line or error | Demo never breaks, and one fallback source |
| Persona bank | Static JSON seeding bot User rows | Generate on demand | Consistent and reviewable |
| Archetypes | Three: Catfish, Ghoster, Dry Texter, each also setting profile quality | Eight varied archetypes | Simpler, clearer demo story |
| Money request | Fictional chat text only, no payment feature | Real or mock payment flow | No real payments or payment data |
| Schema | Four tables with kind and channel columns | Separate tables per concept | Fewer joins and less code |
| Auth | Signed cookie and join code | Full accounts | Fits hackathon scope |
| Players | Exactly two per session | Groups of N | Simpler joining and UI. Groups deferred |
| Real-user chat | One partner chat only | Group chat | No fan-out logic needed |
