## MODIFIED Requirements

### Requirement: A Claude agent's refusal is read from its last message

For a Claude agent on a server, LADO SHALL read a failed turn's status and text from `last_assistant_message` of `StopFailure`, in the forms `API Error: 402 <text>` and `API Error: Request rejected (429) · <text>`; else from `error_details`, `request_too_large: 413 <text>`; a kind `model_not_found` is a 404 with the message as its text. Any other failure SHALL leave the error as the hook's kind. A Claude agent on a built-in model SHALL keep its words as before.

#### Scenario: Quota on a server
- **WHEN** a Claude agent on a server ends a turn with `rate_limit` and the message `API Error: Request rejected (429) · You exceeded your current quota`
- **THEN** the line reads `the model provider limits requests, or the quota is spent (429): You exceeded your current quota`

#### Scenario: A built-in model
- **WHEN** a Claude agent on Claude Code's own login ends a turn with `rate_limit`
- **THEN** the error is as before

#### Scenario: A form LADO does not know
- **WHEN** the message of a turn ended with `server_error` holds no such form
- **THEN** the error is the kind, and the turn stays temporary

#### Scenario: A 402 through the server
- **WHEN** in `server` mode a Claude agent on a server (as its launch records it) ends a turn with `unknown` and the message `API Error: 402 Insufficient credits`, and `lado server` was started without `LADO_MODEL_SERVER`
- **THEN** the turn is a refusal: no resume is planned, and the lead, or the human for the supervisor, is told at once

### Requirement: A server's key is in no error

Before an error's line or body is cut or kept, LADO SHALL replace in it with `***` the value of every variable of a server's key in the agent's environment where its hook's server half runs in the agent's process, the kept key of every LADO model server where it runs in `lado server`, and in the session loop the kept key of the agent's server. The key SHALL be in no line, body, event or log of LADO.

#### Scenario: A server that echoes the key
- **WHEN** a server's 401 repeats the key in its text
- **THEN** the chat's line, the message's body, `lado log` and `lado.db` hold `***` and not the key

#### Scenario: A key at the cut of the line
- **WHEN** the key stands where the line is cut short
- **THEN** no part of it stays in the line

#### Scenario: A Codex agent's refusal
- **WHEN** a server's 401 to a Codex agent repeats the key in its text
- **THEN** the chat's line, the message's body, `lado log` and `lado.db` hold `***` and not the key, though the session loop has no such variable

#### Scenario: A Kilo or OpenCode agent's refusal through the server
- **WHEN** in `server` mode a server's 401 to a Kilo or OpenCode agent repeats the key in its text, and `lado server` has no variable of that key
- **THEN** the chat's line, the message's body, `lado log`, `lado.db` and the error journal hold `***` and not the key
