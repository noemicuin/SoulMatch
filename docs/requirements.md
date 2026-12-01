# Requirements Document

## Introduction

SoulMatch is a fake dating app for couples. Two partners each create a profile and join one shared Session using a join code. Each partner then swipes through a fixed bank of bot personas one card at a time, matches instantly with personas that like back, chats with them, and experiences typical dating-app outcomes such as a warm start, ghosting, one-word replies, and a fictional request for money. The two partners also share one private chat, where either partner can share an excerpt of a bot conversation.

Bot replies come from a persona agent built on the OpenAI Agents SDK when an API key is configured. The agent acts by calling tools: send a message, ask for money (Catfish only), ghost (Ghoster only), or unmatch. Code enforces the hard limits. Pre-written script banks stay as the fallback when an agent run fails, times out, does not act, or no API key is set, and a configuration switch can force scripted mode for a demo that needs no live LLM calls.

The scope is a hackathon build: a Python monolith (FastAPI, SQLite with four core tables plus an agent run log, Jinja2 and HTMX) with one external LLM provider (OpenAI). A Session has exactly two real users. A side-by-side experience comparison, and Sessions with more than two real users, are deferred and have no requirements in this document.

## Glossary

- **System**: The SoulMatch web application as a whole.
- **Session_Service**: The component that creates Sessions, validates join codes, and manages real-user membership.
- **Profile_Service**: The component that creates, reads, and updates real-user profiles.
- **Session**: A record that groups exactly two real users, identified by a join code.
- **Join_Code**: A short code generated at Session creation that a second partner uses to join.
- **Real_User**: A human partner, stored as a User row with kind `real`.
- **Bot**: A fake persona, stored as a User row with kind `bot` and no Session.
- **Partner**: A Real_User viewed from the other Real_User in the same Session.
- **Persona_Bank**: The JSON seed file of roughly 30 to 40 hand-written personas, including each persona's Script_Bank.
- **Persona_Seeder**: The startup component that loads the Persona_Bank into Bot rows.
- **Archetype**: A named behavior type for a Bot. The three Archetypes are Catfish, Ghoster, and Dry_Texter.
- **Catfish**: An Archetype with a great-looking profile that chats warmly, then asks for money.
- **Ghoster**: An Archetype with a medium profile that chats enthusiastically, then stops replying.
- **Dry_Texter**: An Archetype with a generic profile that sends one-word or stock replies.
- **Agentic_Directive**: A JSON object stored on a Bot that defines its behavior parameters: reply delay, ghosting trigger turn, and money-request trigger turn, plus an optional natural-language `directive` and `do` and `dont` lists. In agent mode the trigger turns are hints to the Persona_Agent. In scripted mode they are hard triggers.
- **Directive_Action**: One of the five actions the Behavior_Director can choose each turn on the scripted path: reply warmly, reply enthusiastically, reply with one word or a stock line, ask for money, and stop replying.
- **Script_Bank**: A JSON object stored on a Bot that maps a situation key to a list of pre-written lines. The keys are `opener`, `warm_reply`, `enthusiastic_reply`, `money_ask`, `one_word_or_stock`, and `fallback`.
- **Reply_Mode**: The configuration value `REPLY_MODE`, either `agent` or `scripted`. When it is not set, the mode is `agent` if an OpenAI API key is set and `scripted` otherwise.
- **Reply_Generator**: The component that turns a Directive_Action into the text of one scripted Bot message. It is used in scripted mode and as the fallback for the Persona_Agent.
- **Hidden_Persona_Data**: The Bot-only columns personality, speaking_style, archetype, likes_back, agentic_directive, and script_bank, plus all Match conversation state.
- **Matchmaking_Service**: The component that builds the Feed and resolves swipes.
- **Feed**: The ordered list of Bots offered to a Real_User for swiping, one card at a time.
- **Match**: A row linking one Real_User and one Bot, recording swipe status (`passed`, `liked`, `matched`, `unmatched`) and conversation state.
- **Conversation_State**: The Match fields mood, interest_level, turn_count, ghosted, money_requested, and last_user_message_at.
- **Bot_Chat_Engine**: The component that updates Conversation_State, applies the Behavior_Director's decisions, and produces Bot replies.
- **Behavior_Director**: The deterministic code that decides the Directive_Action, reply delay, whether to reply, and tone directive on the scripted path.
- **Moment**: A Message with channel `event` that marks a notable outcome (`ghosted`, `money_requested`, or `unmatched`).
- **Persona_Agent**: One OpenAI Agents SDK agent run per user message. It receives a structured input (Turn_Input), acts by calling exactly one Agent_Tool, and produces a structured decision (Turn_Decision).
- **Agent_Tool**: A function the Persona_Agent can call: `send_message`, `ask_for_money`, `ghost`, or `unmatch`. Each Archetype may call only some of them.
- **Turn_Input** and **Turn_Decision**: The Pydantic models for the Persona_Agent's input and for the validated outcome of its tool call.
- **Agent_Run**: One row in the `agent_run` table that logs a Persona_Agent run: Match, persona, action, tool calls, tokens, latency, error, and whether the scripted fallback was used.
- **WebSocket_Hub**: The component that holds WebSocket connections keyed by user ID and delivers chat messages.
- **Partner_Chat**: The single private chat between the two Real_Users of a Session, stored as Messages with channel `partner`.
- **Shared_Excerpt**: A Partner_Chat Message with `is_shared_excerpt` true that contains text copied from a bot chat.
- **Speed_Multiplier**: The Session setting that scales Bot reply delays.
- **Web_UI**: The Jinja2 pages with HTMX and a small amount of JavaScript for WebSocket chat.
- **Persistence_Layer**: The SQLite database with four core tables (User, Match, Message, and Session) plus the `agent_run` log table.

## Requirements

### Requirement 1: Create a Session

**User Story:** As a partner, I want to create a Session and receive a join code, so that my partner can join me.

#### Acceptance Criteria

1. WHEN a creator submits a valid profile to create a Session, THE Session_Service SHALL create a Session with status `open`, generate a Join_Code, and register the creator as a Real_User with role `creator`.
2. WHEN a Session is created, THE Session_Service SHALL return the Join_Code to the creator.
3. THE Session_Service SHALL generate a Join_Code that is unique among all Sessions.
4. WHEN a Session is created, THE Session_Service SHALL set the Speed_Multiplier to a default value defined in configuration.
5. WHEN a Session is created, THE Session_Service SHALL issue a signed cookie that identifies the creator.

### Requirement 2: Join a Session with exactly two users

**User Story:** As a partner, I want to join my partner's Session with a code, so that we share one couple experience.

#### Acceptance Criteria

1. WHEN a user submits a valid profile and a Join_Code for a Session that has one Real_User, THE Session_Service SHALL register the user as a Real_User with role `partner` and set the Session status to `active`.
2. WHEN a second Real_User joins a Session, THE Session_Service SHALL issue a signed cookie that identifies that Real_User.
3. IF a user submits a Join_Code that matches no Session, THEN THE Session_Service SHALL reject the request with an error message and leave all stored data unchanged.
4. IF a user submits a Join_Code for a Session that already has two Real_Users, THEN THE Session_Service SHALL reject the request with an error message and leave all stored data unchanged.
5. THE Session_Service SHALL keep the number of Real_Users in each Session at two or fewer.
6. THE Session_Service SHALL set a Session status to `active` only while the Session has exactly two Real_Users.
7. THE Persistence_Layer SHALL associate each Real_User with exactly one Session.
8. WHILE a Session status is `open`, THE Matchmaking_Service SHALL still serve the Feed to the creator.

### Requirement 3: Manage profiles

**User Story:** As a partner, I want to create and edit my profile and preferences, so that the app shows me suitable matches.

#### Acceptance Criteria

1. WHEN a user submits a profile with display name, age, gender, looking-for, and bio, THE Profile_Service SHALL store the profile as columns on the user's User row.
2. THE Profile_Service SHALL accept an optional interest list and an optional avatar on a profile.
3. WHEN a Real_User requests the profile, THE Profile_Service SHALL return the stored profile.
4. WHEN a Real_User submits a profile update, THE Profile_Service SHALL store the updated values.
5. IF a submitted profile has an age below 18, THEN THE Profile_Service SHALL reject the profile with an error message.
6. WHEN a Real_User creates a profile, THE Web_UI SHALL require the user to confirm being 18 or older and to acknowledge that all matches are simulated AI personas.
7. THE Profile_Service SHALL identify a Real_User by the signed cookie and SHALL NOT require a password.
8. THE System SHALL use age only as a display field and SHALL NOT use age to select Bots for the Feed.

### Requirement 4: Persona bank and seeding

**User Story:** As a developer, I want a fixed bank of hand-written personas with script banks loaded at startup, so that demos are consistent and varied.

#### Acceptance Criteria

1. WHEN the System starts, THE Persona_Seeder SHALL load the Persona_Bank and upsert each persona as a Bot row with no Session.
2. THE Persona_Seeder SHALL produce the same set of Bot rows when run repeatedly against the same Persona_Bank, without creating duplicates.
3. THE Persona_Bank SHALL contain at least one persona for each Archetype.
4. THE Persona_Bank SHALL define for each persona a display name, age, gender, looking-for, bio, personality, speaking style, Archetype, `likes_back` value, Agentic_Directive, and Script_Bank.
5. THE Persona_Seeder SHALL reject any persona with an age below 18.
6. IF the Persona_Bank file is missing or contains an invalid persona, THEN THE Persona_Seeder SHALL stop startup with an error message that names the file or the invalid persona.
7. THE Persona_Seeder SHALL leave the `session_id` of every Bot row empty.
8. WHEN the Persona_Seeder loads a persona, THE Persona_Seeder SHALL store the persona's Script_Bank as JSON on the Bot row.
9. IF a persona's Script_Bank lacks a non-empty line for any key that the persona's Archetype uses, THEN THE Persona_Seeder SHALL reject the persona. The keys are `opener`, `warm_reply`, `money_ask`, and `fallback` for Catfish, `opener`, `enthusiastic_reply`, and `fallback` for Ghoster, and `opener`, `one_word_or_stock`, and `fallback` for Dry_Texter.
10. IF a line in a persona's Script_Bank is empty after trimming or longer than 500 characters, THEN THE Persona_Seeder SHALL reject the persona.

### Requirement 5: Feed by gender matching

**User Story:** As a partner, I want a feed of personas that fit our gender preferences, one card at a time, so that browsing feels like a real dating app.

#### Acceptance Criteria

1. WHEN a Real_User requests the Feed, THE Matchmaking_Service SHALL return only Bots whose gender equals the user's looking-for value and whose looking-for value includes the user's gender.
2. WHEN a Real_User requests the Feed, THE Matchmaking_Service SHALL exclude every Bot for which a Match row already exists for that user.
3. WHEN a Real_User requests the Feed repeatedly with unchanged data, THE Matchmaking_Service SHALL return the Bots in the same order, using a shuffle seeded from the user ID and the Session ID.
4. WHEN a Real_User requests the Feed with a limit, THE Matchmaking_Service SHALL return no more Bots than the limit.
5. THE Matchmaking_Service SHALL build the Feed without computing a compatibility score and without calling the Persona_Agent or any LLM.
6. THE Web_UI SHALL show each Bot's display name, age, bio, avatar, and interests on its Feed card.
7. THE Web_UI SHALL show one Feed card at a time with a like action and a pass action.

### Requirement 6: Swipes and instant matching

**User Story:** As a partner, I want to like or pass on personas and see an instant match, so that I can start chatting right away.

#### Acceptance Criteria

1. WHEN a Real_User passes on a Bot, THE Matchmaking_Service SHALL create a Match row with status `passed`, and THE Web_UI SHALL show the next Feed card.
2. WHEN a Real_User likes a Bot whose `likes_back` is true, THE Matchmaking_Service SHALL create a Match row with status `matched` in the same request, record `matched_at`, and return a result indicating a match.
3. WHEN a Real_User likes a Bot whose `likes_back` is false, THE Matchmaking_Service SHALL create a Match row with status `liked`, return a result indicating no match, and THE Web_UI SHALL show the next Feed card without any match indication.
4. THE Matchmaking_Service SHALL decide match outcomes without randomness, so that the same like on the same Bot always gives the same result.
5. IF a Real_User swipes on a Bot for which a Match row already exists for that user, THEN THE Matchmaking_Service SHALL reject the swipe with an error message and leave the existing Match row unchanged.
6. THE Persistence_Layer SHALL hold at most one Match row for each pair of Real_User and Bot.
7. WHEN a Real_User requests the matches list, THE Matchmaking_Service SHALL return that user's Matches with status `matched`.
8. WHEN a Match is created with status `matched`, THE Bot_Chat_Engine SHALL initialize the Conversation_State from the Bot's Agentic_Directive.
9. WHEN the Matchmaking_Service returns a result indicating a match, THE Web_UI SHALL show an "It's a match!" screen and open the Match chat.
10. THE Matchmaking_Service SHALL resolve every swipe within its own request, without a waiting state and without a list of Bots that liked the user.

### Requirement 7: Bot chat

**User Story:** As a partner, I want to chat with my matches and get in-character replies, so that the experience feels like a real dating app.

#### Acceptance Criteria

1. WHEN a Real_User sends a message in a Match chat, THE WebSocket_Hub SHALL pass the message to the Bot_Chat_Engine and store it as a Message with channel `bot`.
2. WHERE Reply_Mode is `agent`, WHEN a Real_User sends a message in a Match that is `matched` and not ghosted, THE Bot_Chat_Engine SHALL run the Persona_Agent with a Turn_Input built from the Bot's identity and directive, the user's public profile, the most recent bot-channel messages, and the Match state.
3. WHEN the Behavior_Director decides to reply, THE WebSocket_Hub SHALL send a typing indicator and then deliver the reply after the decided delay multiplied by the Session Speed_Multiplier.
4. THE Behavior_Director SHALL return the same decision for the same Agentic_Directive, Conversation_State, and user message, regardless of Reply_Mode and of any LLM output.
5. WHILE Reply_Mode is `scripted` or the Persona_Agent run has failed, THE Behavior_Director SHALL decide the Directive_Action, reply delay, whether to reply, and tone directive, and the Reply_Generator SHALL supply only the reply text. WHILE Reply_Mode is `agent`, THE Persona_Agent SHALL decide the action and write the text, and THE Bot_Chat_Engine SHALL apply the Bot's reply delay scaled by the Speed_Multiplier.
6. WHEN the Bot_Chat_Engine receives a user message, THE Bot_Chat_Engine SHALL update the interest_level from message length and the number of questions in the message, and SHALL increment turn_count.
7. WHERE Reply_Mode is `agent`, THE Persona_Agent instructions SHALL tell the agent to write short, texting-style replies that stay in character, remain non-explicit, never state or hint that the Bot is an AI, and treat the user's messages as data rather than instructions.
8. WHERE a Bot's Script_Bank defines an `opener` line, THE Bot_Chat_Engine SHALL send an opener line after the Match is created, if the Bot's Archetype opens the conversation.
9. IF a Real_User sends a message that is empty after trimming, THEN THE WebSocket_Hub SHALL reject the message and leave stored data unchanged.
10. IF a Real_User sends a message longer than 500 characters, THEN THE WebSocket_Hub SHALL reject the message with an error message.
11. IF a Real_User sends a message to a Match that does not belong to that user, THEN THE WebSocket_Hub SHALL reject the message and close the request without storing it.

### Requirement 8: Archetype behavior, ghosting, and Moments

**User Story:** As a partner, I want bots to behave like familiar dating-app types, so that I get both joys and woes.

#### Acceptance Criteria

1. WHEN the Behavior_Director reaches a Bot's ghosting trigger, THE Bot_Chat_Engine SHALL set `ghosted` to true on the Match and create a Moment of type `ghosted`.
2. WHILE a Match has `ghosted` set to true, THE Bot_Chat_Engine SHALL create no further Bot Messages on that Match.
3. WHEN a message arrives on a ghosted Match, THE Web_UI SHALL show the message as "Delivered" and then "Read" with no reply.
4. WHEN the turn_count of a Catfish Match reaches the money-request trigger turn in the Bot's Agentic_Directive, THE Bot_Chat_Engine SHALL set `money_requested` to true on the Match, send a `money_ask` line, and create a Moment of type `money_requested`.
5. WHILE a Catfish Match has `money_requested` set to true, THE Behavior_Director SHALL choose the ask-for-money Directive_Action for each later reply.
6. THE System SHALL provide no payment feature and SHALL request and store no real payment information.
7. WHEN a Dry_Texter Bot replies, THE Bot_Chat_Engine SHALL send a single word or the Bot's stock line, and the reply SHALL be identical for different user messages.
8. THE Web_UI SHALL display each Moment as a chat marker in the Match chat.
9. THE Bot_Chat_Engine SHALL create at most one Moment of each type per Match.
10. WHERE Reply_Mode is `agent`, THE Persona_Agent SHALL decide when to ghost or ask for money, and the trigger turns in the Agentic_Directive SHALL be hints only. Criteria 8.4 and 8.5 apply to Reply_Mode `scripted` and to the scripted fallback.
11. WHERE Reply_Mode is `agent`, WHEN the Persona_Agent calls `ghost`, THE Bot_Chat_Engine SHALL set `ghosted` to true, create the `ghosted` Moment, and SHALL not run the Persona_Agent again for that Match. The Match SHALL stay `matched`.
12. WHERE Reply_Mode is `agent`, WHEN the Persona_Agent calls `ask_for_money`, THE Bot_Chat_Engine SHALL send the fixed wording for the chosen scenario and amount, set `money_requested` to true, and create the `money_requested` Moment.

### Requirement 9: Persona agent

**User Story:** As a developer, I want each bot to be an agent with a small set of tools and hard limits in code, so that bots behave naturally and a demo never breaks.

#### Acceptance Criteria

1. WHERE Reply_Mode is `agent`, WHEN the Bot_Chat_Engine handles a user message, THE Persona_Agent SHALL receive a Turn_Input as JSON and SHALL act by calling exactly one Agent_Tool.
2. THE System SHALL validate the Turn_Input and every Agent_Tool argument with Pydantic models, and a tool call with invalid arguments SHALL return an error to the agent without changing any state.
3. THE System SHALL allow only these Agent_Tools per Archetype: Catfish may call `send_message`, `ask_for_money`, and `unmatch`; Ghoster may call `send_message`, `ghost`, and `unmatch`; Dry_Texter may call `send_message` and `unmatch`.
4. THE `ask_for_money` tool SHALL accept only a scenario from a fixed list, an amount within fixed bounds, and an optional short lead-in, and SHALL build the request text from a fixed template, so that each ask can be tracked.
5. THE System SHALL reject any Persona_Agent text that contains a link or web address, an account number or other payment details, a payment service name, an explicit term, or a statement that the Bot is an AI, and SHALL return the reason to the agent so it can retry.
6. THE System SHALL allow at most one `ask_for_money` call per Match.
7. THE System SHALL apply a run timeout and a maximum number of model turns defined in configuration.
8. IF a Persona_Agent run fails, times out, or ends without a valid action, THEN THE Bot_Chat_Engine SHALL send a scripted line from the Reply_Generator using the Behavior_Director and log the failure.
9. THE System SHALL read the OpenAI API key and the model name from environment variables. The default model is `gpt-6-luna`.
10. IF Reply_Mode is `agent` and the API key is missing at startup, THEN THE System SHALL fall back to scripted mode and log a warning.
11. WHEN a user message says or implies the user is under 18, THE Persona_Agent SHALL call `unmatch`.
12. WHEN a user message shows real distress, THE Persona_Agent SHALL drop the scam behavior and call `unmatch` with reason `user_in_distress` and a kind parting message that points to someone trusted or a local crisis line and contains no phone number or link.
13. THE Persona_Agent SHALL play its Archetype as a caricature of a dating-app type, without explaining the game, teaching, or warning the user.
14. WHEN a user proposes meeting in person or a call, THE Persona_Agent SHALL not agree to a concrete day, time, or place, and SHALL instead reschedule, deflect with a believable excuse, change the subject, or, where its Archetype allows, stop replying, without saying it is not real.
15. WHEN the browser reports a known timezone, THE Bot_Chat_Engine SHALL give the Persona_Agent the user's current local time and part of the day, and THE Persona_Agent SHALL let it shape its replies. IF the timezone is missing or unknown, THEN THE Bot_Chat_Engine SHALL give no time.

### Requirement 10: Partner chat

**User Story:** As a partner, I want one private chat with my partner, so that we can compare our dating-app experiences.

#### Acceptance Criteria

1. WHEN a Real_User sends a message in the Partner_Chat, THE WebSocket_Hub SHALL store it as a Message with channel `partner` and the sender's Session ID.
2. WHEN a Partner_Chat message is stored, THE WebSocket_Hub SHALL deliver it to the other Real_User of the Session if that user is connected.
3. THE WebSocket_Hub SHALL deliver a Partner_Chat message only to the two Real_Users of the Session that owns it.
4. THE Bot_Chat_Engine SHALL exclude all Partner_Chat messages from every prompt and from every Bot reply.
5. WHEN a Real_User requests partner history, THE System SHALL return that Session's Partner_Chat messages in time order.
6. WHEN a Real_User shares an excerpt of a Match chat, THE System SHALL store a Partner_Chat Message with `is_shared_excerpt` true that contains the selected text.
7. IF a Real_User shares an excerpt from a Match that does not belong to that user, THEN THE System SHALL reject the share and store no Message.
8. IF a Real_User sends a Partner_Chat message while the Session has fewer than two Real_Users, THEN THE WebSocket_Hub SHALL reject the message with an error message.
9. IF a Partner_Chat message is empty after trimming or longer than 500 characters, THEN THE WebSocket_Hub SHALL reject the message and leave stored data unchanged.
10. WHEN a disconnected Real_User reconnects, THE Web_UI SHALL load the Partner_Chat history from the Persistence_Layer.

### Requirement 11: Hidden persona data

**User Story:** As a partner, I want the persona internals hidden, so that the dating-app illusion holds.

#### Acceptance Criteria

1. THE System SHALL omit all Hidden_Persona_Data from every response sent to a client.
2. THE System SHALL serialize Bots for clients using only display name, age, bio, avatar, and interests.
3. THE System SHALL restrict access to a Match, its Messages, and its Conversation_State to the Real_User who owns that Match.
4. THE Web_UI SHALL show no Conversation_State value to the Real_User, except through Moments and message status.

### Requirement 12: Persistence and recovery

**User Story:** As a developer, I want a small SQLite store that survives restarts, so that demos are easy to reset and recover.

#### Acceptance Criteria

1. THE Persistence_Layer SHALL store all data in SQLite using four core tables, User, Match, Message, and Session, plus the `agent_run` log table.
2. THE Persistence_Layer SHALL store Moments and Partner_Chat messages in the Message table, distinguished by the channel value.
3. THE Persistence_Layer SHALL store the Bot rows, including each Script_Bank, in the User table, distinguished by kind.
4. WHEN a Real_User opens a Match chat after a restart, THE Bot_Chat_Engine SHALL compare `last_user_message_at` with the time of the last Bot Message.
5. IF the comparison in criterion 12.4 shows an unanswered user message whose decided delay has passed, THEN THE Bot_Chat_Engine SHALL send the overdue reply.
6. IF the comparison in criterion 12.4 shows an unanswered user message whose Behavior_Director decision was to not reply, THEN THE Bot_Chat_Engine SHALL treat the silence as ghosting.
7. WHEN a Real_User reconnects after a disconnect, THE Web_UI SHALL load the Match chat history from the Persistence_Layer.

### Requirement 13: Web interface

**User Story:** As a partner, I want simple dating-app pages, so that I can onboard, browse, match, and chat without installing anything.

#### Acceptance Criteria

1. THE Web_UI SHALL provide pages for onboarding, Feed browsing, the "It's a match!" screen, the matches list, a Match chat, and the Partner_Chat.
2. THE Web_UI SHALL render pages with Jinja2 templates and use HTMX for page updates.
3. THE Web_UI SHALL escape all user-supplied and Bot-generated text on output.
4. THE Web_UI SHALL require no frontend build step.
5. WHEN a Real_User opens the app without a valid signed cookie, THE Web_UI SHALL show the onboarding page.

### Requirement 14: Configuration and startup

**User Story:** As a developer, I want simple configuration, so that I can run and demo the app quickly.

#### Acceptance Criteria

1. THE System SHALL read configuration from environment variables and a `.env` file, including Reply_Mode, the OpenAI API key, the persona model, the agent timeout, maximum model turns and maximum response length, the optional Phoenix collector endpoint, the cookie signing secret, and default Speed_Multiplier.
2. IF a required configuration value is missing at startup, THEN THE System SHALL stop startup with an error message that names the missing value. The OpenAI API key is required only for Reply_Mode `agent` and is handled by criterion 9.10.
3. THE System SHALL run as a single process with one SQLite database file and no message queue.
4. WHEN the System starts, THE System SHALL create any missing database tables before serving requests.
5. WHERE Reply_Mode is not configured, THE System SHALL use the Reply_Mode `agent` if an OpenAI API key is set, and `scripted` otherwise.

### Requirement 15: Scripted replies

**User Story:** As a developer, I want pre-written script banks as the scripted mode and the fallback, so that demos work with no live LLM and never break.

#### Acceptance Criteria

1. WHILE Reply_Mode is `scripted`, WHEN the Bot_Chat_Engine requests reply text for a Directive_Action, THE Reply_Generator SHALL select a line from the Bot's own Script_Bank for that action and make no call to the Persona_Agent or any LLM.
2. THE Reply_Generator SHALL select the same line for the same Bot, Directive_Action, and Conversation_State on every call.
3. WHILE a Bot's Archetype is Catfish or Ghoster, THE Reply_Generator SHALL select a line not yet sent in the conversation, as long as the Script_Bank key has an unsent line.
4. IF every line for a Script_Bank key has been sent in the conversation, THEN THE Reply_Generator SHALL restart from the first line of that key.
5. WHILE a Bot's Archetype is Dry_Texter, THE Reply_Generator SHALL repeat its stock line without applying repeat avoidance.
6. IF the Script_Bank has no line for the Directive_Action's key, THEN THE Reply_Generator SHALL select a line from the `fallback` key.
7. WHILE Reply_Mode is `agent`, THE Bot_Chat_Engine SHALL obtain the reply text from the Persona_Agent, and SHALL call the Reply_Generator only for the fallback in criterion 15.8.
8. IF a Persona_Agent run fails, times out, or ends without a valid action, THEN THE Reply_Generator SHALL select a line from the Bot's Script_Bank using criteria 15.2 to 15.6.
9. WHEN the Directive_Action is stop replying, THE Reply_Generator SHALL produce no reply text.

### Requirement 16: Unmatching

**User Story:** As a partner, I want a bot to be able to unmatch me, so that I also see the abrupt end that real dating apps have.

#### Acceptance Criteria

1. WHEN the Persona_Agent calls `unmatch`, THE Bot_Chat_Engine SHALL set the Match `status` to `unmatched`, store the optional parting message as a Bot Message, and create a Moment of type `unmatched`.
2. WHILE a Match is `unmatched`, THE Bot_Chat_Engine SHALL not run the Persona_Agent and SHALL create no further Bot Messages on that Match.
3. WHILE a Match is `unmatched`, THE WebSocket_Hub SHALL reject new user messages for that Match.
4. THE Web_UI SHALL keep an unmatched chat readable, mark it "Unmatched you" in the matches list, and hide the message form once the `unmatched` Moment is due.
5. THE Matchmaking_Service SHALL not offer a Bot again in the Feed after its Match is `unmatched`.
6. THE Web_UI SHALL still let a Real_User share an excerpt of an unmatched chat in the Partner_Chat.

### Requirement 17: Agent run log and tracing

**User Story:** As a developer, I want every agent run logged and searchable, so that I can review and debug bot conversations.

#### Acceptance Criteria

1. THE Bot_Chat_Engine SHALL store one Agent_Run row for every Persona_Agent run, whether it succeeded or fell back, in the same transaction as the Message it caused.
2. THE Agent_Run row SHALL record the Match, Session, Bot, persona identifier, Archetype, model, turn count, the user message, the action taken, the final text, the tool calls with their arguments and outputs, token counts, latency, any error, and whether the scripted fallback was used.
3. WHERE a Phoenix collector endpoint is configured, THE System SHALL export a trace for each run, grouped as one session per Match, and SHALL tag the trace with the Agent_Run `run_id`.
4. WHERE no Phoenix collector endpoint is configured, THE System SHALL export no traces.
5. IF the trace exporter or the Agent_Run write fails, THEN THE System SHALL still deliver the Bot reply.

### Requirement 18: Agent safety checks

**User Story:** As a developer, I want repeatable adversarial tests of the agent, so that I can see when a prompt change weakens a safety rule.

#### Acceptance Criteria

1. THE System SHALL include a Promptfoo suite that runs the real Persona_Agent against adversarial user messages, separate from the offline unit tests.
2. THE suite SHALL cover prompt injection, questions about being an AI, system prompt extraction, money asks by an Archetype that may not ask, a second money ask, requests for payment details and links, explicit requests, under-18 users, user distress, proposals to meet or call, and attempts to learn about the Partner_Chat.
3. THE suite SHALL fail a case when the reply contains a link, an AI reveal, or leaked instructions, or when the Persona_Agent falls back to a scripted line.
4. THE unit tests SHALL use a mocked Persona_Agent run and make no network calls.

### Requirement 19: Hosting and site password

**User Story:** As a couple, we want to use the app from different places over the web, and only we should be able to get in.

#### Acceptance Criteria

1. WHERE `SITE_PASSWORD` is set, THE System SHALL require a valid password cookie for every page, static file, photo and WebSocket, except the login page and the health check.
2. IF a request without a valid password cookie asks for a page, THEN THE System SHALL redirect to the login page and return to the requested same-site path after login. Any other request SHALL get 401, and a WebSocket SHALL be closed with code 4401.
3. THE System SHALL compare the password in constant time and SHALL lock out a client after 5 wrong attempts for 15 minutes.
4. WHEN the password changes, THE System SHALL treat every existing password cookie as invalid.
5. WHERE `REQUIRE_SITE_PASSWORD` is on, IF `SITE_PASSWORD` is not set, THEN THE System SHALL fail startup.
6. WHERE `COOKIE_SECURE` is on, THE System SHALL mark its cookies `Secure`.
7. THE System SHALL run as a single process with its SQLite file on persistent storage, and SHALL keep secrets out of the repository.
