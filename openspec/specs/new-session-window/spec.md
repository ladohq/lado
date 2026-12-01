# new-session-window Specification

## Purpose
The New session window and its Resume mode: the place first as one list of recent places and other ways, the task second, the team as one line, a footer that says what is missing, and the agent's default for a new session.

## Requirements

### Requirement: The window asks for the place, then the task, then shows the team

The New session window SHALL show, top to bottom: **Where** (one combobox), **Task** (a text
field), **Team** (a one-line summary with Change), then a footer that never scrolls with
Cancel and the start button. The window SHALL have no source switch and no Advanced row.

#### Scenario: The fields in order
- **WHEN** the human opens New session with past sessions
- **THEN** the window shows Where, Task and Team in that order, and no From scratch |
  Folder | Clone from URL | Project switch

### Requirement: Where lists the recent places and the other ways

Where's list SHALL show a group **Recent**: the places of the latest started sessions, at most
10, latest first, a folder by its last segment and its path muted, a project repository by its
name and `in project <title>` muted, each with the time its session started (a running one) or
stopped, on one line; then a group **Somewhere else**: Other folder…, Clone from URL…, New empty
folder… and Project….

#### Scenario: A folder and a project repository
- **WHEN** the human started a session in `~/workspace/webapp` today and one in the
  repository `backend` of the project Shop yesterday, and opens Where's list
- **THEN** Recent lists `webapp` first, then `backend` with `in project Shop`

#### Scenario: Another way
- **WHEN** the human picks Clone from URL…
- **THEN** Where shows Clone from URL with the fields Repository URL, Branch and Clone into
  under it, and the start button reads `Clone and start in <folder>`

### Requirement: Where takes a typed path

Typing a path (starting with `/` or `~`) in Where SHALL list `Use folder <path>` first, then
the subfolders of its parent that start with what follows the last `/`, as the folder check
gives them; the arrow keys and Enter pick one, the first Esc closes only the list.

#### Scenario: A typed path
- **WHEN** the human types `~/workspace/we`
- **THEN** the list shows `Use folder ~/workspace/we` and `webapp/`, and Enter on `webapp/`
  puts `~/workspace/webapp` in Where

### Requirement: The window opens on the last place

The New session window SHALL open with Where on the first recent place and the focus in
Task; with no recent places, on New empty folder with the focus in Folder name; opened from a
project's page, on that project (and repository). It SHALL show no message above Where. When the
recent places come after the human moved the focus within the window, the window SHALL set Where
and leave the focus where the human put it.

#### Scenario: Back where the human worked
- **WHEN** the latest started session ran in `~/workspace/webapp`, and the human opens New
  session
- **THEN** Where shows `webapp`, the folder is checked, the focus is in Task, and the start
  button names the place

#### Scenario: The first session ever
- **WHEN** LADO has no sessions and the human opens New session
- **THEN** Where shows New empty folder and no message stands above it

#### Scenario: The recent places come late
- **WHEN** the human opens New session and moves the focus to Cancel before the recent places
  come
- **THEN** Where shows the last place once they come, the focus stays on Cancel, and Enter
  closes the window

### Requirement: Task is a visible field sent as the first message

Task SHALL be a visible text field of three lines with the placeholder `What should the team
do?`, Enter making a new line; its trimmed text SHALL go as `prompt` of the start or the
resume, none for white space; over `Limits.max_message` it SHALL say `<n> characters, the
limit is <limit>` and keep the start button off.

#### Scenario: A task sent
- **WHEN** the human types `Add a contact form` in Task and starts the session
- **THEN** the request carries `prompt: "Add a contact form"`, and the session's Activity
  shows it as the human's message

### Requirement: Team is a summary that opens the rarely changed fields

Team SHALL read `Kits <kits> · Agent <CLI title> · Permissions <mode's summary>` with
**Change**; Change SHALL open Agent, Model, Kits (with `+ Add kit` and an info button that says
what kits are), Permissions and Switch off, and read Hide while open. A refusal of one of these
fields SHALL open Team and put the focus on that field.

#### Scenario: The summary
- **WHEN** the folder's last session ran Claude Code with the kit `default` in mode `default`
- **THEN** Team reads `Kits default`, `Agent Claude Code` and `Permissions Asks before
  changes`, and no Name

#### Scenario: A refused model opens Team
- **WHEN** the start is refused for the model
- **THEN** Team opens, the Model field shows the refusal and has the focus

### Requirement: The agent comes from the folder, else from the last session

A new session with no provider given SHALL take, in order: the provider of the folder's last
session if installed, else that of the latest started session of any folder if installed,
else the only one installed; else none, and `lado start` refuses and names the installed
ones. `lado start` and the window SHALL use this one rule.

#### Scenario: A new folder after a Claude session
- **WHEN** Claude Code and Codex CLI are installed, the latest session ran `claude`, and the
  human starts in a folder with no sessions
- **THEN** `lado start` takes `claude` and prints `claude (your last session)`, and the
  window's Team reads `Agent Claude Code`

#### Scenario: No session at all
- **WHEN** two CLIs are installed and LADO has no sessions
- **THEN** `lado start` refuses with `which agent CLI should the session run?` and the
  window shows Agent `choose…`

### Requirement: Permissions are named in words

Permissions SHALL list the agent's modes as radio rows titled by the provider's words for
each, the description shown under the chosen row and always under a risky one; a mode with
no words SHALL be listed by its CLI value; a mode the provider takes only as another name of
one of its modes SHALL NOT be listed; an agent with no modes SHALL show `No permission
modes.` and Team no Permissions.

#### Scenario: Claude Code's risky mode
- **WHEN** Team is open for Claude Code
- **THEN** the row `Full access, never ask ⚠` shows its description even when not chosen,
  and `Ask before changes (recommended)` is chosen by default

#### Scenario: A mode with no words
- **WHEN** a provider lists a mode `manual` with no words
- **THEN** the row reads `manual` and has no description

#### Scenario: Claude Code's auto mode
- **WHEN** Team is open for Claude Code and the human chooses `Let Claude judge the risk`
- **THEN** the row shows `Checks each action for risk, runs what it judges safe and stops the
  rest. Needs a plan and model with Claude Code's auto mode.`, Team reads `Permissions Claude
  judges the risk`, and no row reads `auto` or `manual`

### Requirement: A name taken elsewhere gives the free name

When another session has the automatic name, the window SHALL take the next free one; a name the
human typed that is taken SHALL be refused under Task with `aria-invalid` on Name and `Use <next
free name>`; a `409` after the press SHALL show the core's text there, focus Name and offer `Use
<next free name>`, leaving Team as it is.

#### Scenario: A running session has the name
- **WHEN** the session `webapp` runs and the window opens on `~/workspace/webapp` with Task empty
- **THEN** Name reads `webapp-2` and the footer has one start button

#### Scenario: A race
- **WHEN** another window starts `webapp-2` before the press and the start is refused with 409
- **THEN** the core's text stands under Task with `Use webapp-3`, and the focus is on Name

### Requirement: The footer says what is missing

While the start button is off, the footer SHALL show `To start: ` and the missing items as
links that focus their fields (opening Team when needed): choose a place, wait for the check,
name the folder, name the session, choose another name, shorten the name, wait for the agent
CLIs, choose an agent (also when their list failed), choose a kit, choose a smaller folder,
choose another folder, set the commit author, wait for the count, fix the model, shorten the
task, log in to `<CLI>`.

#### Scenario: The agent CLIs not known yet
- **WHEN** the folder will do and `/api/providers` has not answered
- **THEN** the start button is off and the footer reads `To start: wait for the agent CLIs`

#### Scenario: Enter beside a stopped session
- **WHEN** the place has a stopped session, Task is empty and the human presses Enter in a
  field of the window
- **THEN** the window starts the new session under the free name, as its button `Start new
  session <free name>` would; the stopped session stays stopped

#### Scenario: No agent chosen
- **WHEN** two CLIs are installed and none is suggested
- **THEN** Team shows Agent `choose…` in its summary and the footer reads `To start: choose
  an agent`; the link puts the focus on Agent

#### Scenario: No kit
- **WHEN** the human removes the last kit
- **THEN** the footer reads `To start: choose a kit`; the link opens Team with the focus on
  `+ Add kit`

### Requirement: Secondary explanations are behind an info button

An explanation that is not needed to act SHALL be behind an info button beside its label,
named `About <field>`, opened and closed by a press or Enter, closed by Esc (the window
stays), by a press outside, by another info button or by Tab; hover SHALL open nothing.

#### Scenario: About Task
- **WHEN** the human presses the info button beside Task
- **THEN** a popover reads `The team gets this as its first message and answers in the chat.
  You can leave it empty.`, the focus stays on the button, and Esc closes it without closing
  the window

### Requirement: The window's frame keeps the footer in view

The window SHALL stand 40 px from the top and grow down, its body scrolling and its footer
not; at 760 px or less it SHALL be a full-screen sheet with targets of at least 44 px and the
footer above the screen's safe area. On the sheet every field SHALL be 44 px high but Name on
Task's label row, every button of a note at least 44 px high (a link within a note's sentence
excepted), and a kit chip's × SHALL keep a 32 px look with a 44×44 px hit area.

#### Scenario: A phone
- **WHEN** the window is open with Team open on a 390×844 screen
- **THEN** the start button is in view without scrolling, and the body scrolls under it

#### Scenario: The sheet's fields and buttons
- **WHEN** the window is open with Team open on a 390×844 screen and the model's server does
  not answer
- **THEN** Agent, `+ Add kit`, Model, Switch off and the place's fields are 44 px high, Name's
  field 30 px, and `Check again` and `Use <CLI>'s settings` under Model at least 44 px high

#### Scenario: A kit's ×
- **WHEN** the human taps 5 px outside the drawn × of the kit chip `default` on a 390 px screen
- **THEN** the kit `default` is removed from Kits

### Requirement: The start button keeps the focus and a refusal takes it to the field

While a start, set-up or resume runs, the button SHALL stay focusable, marked
`aria-disabled`, and read `Starting…`, `Setting up…` or `Resuming…`; a refusal SHALL put the
focus on the field to fix, else on the refusal. Each note under a field SHALL be in the
field's `aria-describedby`, and a refusal SHALL set `aria-invalid` on it.

#### Scenario: A refused start
- **WHEN** a start is refused for the session's name
- **THEN** the focus is on Name, which has `aria-invalid="true"`, never on the page's body

### Requirement: The window keeps its draft until a start

Closing the New session window without a start SHALL keep Where's choice, Task and the Team
fields, the model picked too (for the agent CLI it was picked for), for its next opening in
the page; a start SHALL clear them, and a reload of the page loses them. A Where nobody chose
before the close SHALL NOT be kept as a choice.

#### Scenario: Esc with a task typed
- **WHEN** the human types a task, presses Esc and opens New session again
- **THEN** Task holds the text and Where the same place

#### Scenario: A place chosen before the recent places came
- **WHEN** the recent places answer late, the human picks New empty folder, presses Esc before
  the answer, and opens New session again
- **THEN** Where shows New empty folder, not the last place

### Requirement: The Resume window says what resuming keeps

The Resume window SHALL be titled `Resume session`, show `<name> · stopped <when>` with an
info button and `Start a new session instead`, Where fixed, a field **Message** sent as
`prompt`, and the button `Resume <name>`; `Start a new session instead` SHALL turn it into
New session on the same place with the free name.

#### Scenario: Start a new session instead
- **WHEN** the human presses `Start a new session instead` in the Resume window of `webapp`
- **THEN** the window becomes New session on `~/workspace/webapp` with Name `webapp-2`

### Requirement: The rail's item is New session

The rail's item that opens the window SHALL be named `New session`, as the list's `+` and the
window's title are.

#### Scenario: The rail
- **WHEN** the human hovers the rail's item that opens the window
- **THEN** its name and tooltip read `New session`

### Requirement: A stopped session of the place leaves the new session the free name

When the place has a stopped session of its default name, the New session window SHALL name the
new session by the free name, say `Session <name> stopped here <when>` under Where, and show one
start button, `Start new session <name>`, the primary; it SHALL NOT offer to resume the
stopped session, which the human resumes from its page or the session list.

#### Scenario: Back to a stopped session
- **WHEN** `~/workspace/webapp` has the stopped session `webapp` and the window opens on it
- **THEN** Name reads `webapp-2`, the line under Where says `Session webapp stopped here`,
  and the footer shows Cancel and `Start new session webapp-2` as the primary, no `Resume webapp`

#### Scenario: A new task
- **WHEN** the human types a task without Latin words (`Добавить форму`) and presses `Start new
  session webapp-2`
- **THEN** the window starts `webapp-2` with the task, and `webapp` stays stopped

#### Scenario: The last launch was on another CLI's model
- **WHEN** the Claude Code session `nologin` on `CloudClaude` is stopped in a folder whose last
  launch is a Codex session on `CloudCodex`, neither CLI logged in, and the window opens there
- **THEN** it offers no Resume, and the Resume window of `nologin` (from its page) resumes it on
  Claude Code and `CloudClaude`

#### Scenario: A task names the session
- **WHEN** `~/workspace/webapp` has the stopped session `webapp` and the human types `LAD-263
  Fix the login redirect` in Task
- **THEN** the line under Where still says `Session webapp stopped here`, and the button reads
  `Start new session lad-263`

### Requirement: Name stands on Task's label row

The New session window SHALL show the session's name as a field **Name** with an info button on
the right of Task's label row, for a folder, a project's repository and a clone, and SHALL NOT
show it in Team. A new empty folder SHALL have no Name field, its Folder name noting `Also the
session’s name.`; the Resume window SHALL have none. At 760 px or less the free room of the row
SHALL fall between Task's info button and `Name`.

#### Scenario: The name beside Task
- **WHEN** the human opens New session on the project `lado`'s repository `lado`
- **THEN** Task's label row reads `Task`, its info button, then `Name`, its info button and a
  field holding `lado`, and Team's summary has no Name

#### Scenario: A phone
- **WHEN** the window is 390 px wide with the Name field
- **THEN** `Task ⓘ` stands at the left, `Name ⓘ` and its field at the right, and the gap
  between them is wider than the gap inside either

#### Scenario: A new empty folder
- **WHEN** Where is New empty folder
- **THEN** Task's label row has no Name field and Folder name notes `Also the session’s name.`

### Requirement: LADO names the session from the task's tracker key, else from the place

Until the human types in Name, the field SHALL hold the automatic name: the first tracker key
anywhere in the task, in small letters; else the place's `default_name`. The task's other words
SHALL NOT make a name. The next
free number added when a session has it, with the note `Name: <base> exists already, so this
one is <id>.` It SHALL follow the task 300 ms after the last keystroke, the place and the
sessions.

#### Scenario: A tracker key
- **WHEN** the human types `LAD-263: the codex model must win`, `[LAD-263] the codex model` or
  `LAD-263 Fix the login` in Task
- **THEN** Name reads `lad-263`

#### Scenario: A key anywhere in the task
- **WHEN** the task is `Fix LAD-263 in the doctor text`, or `Fix the login` with `LAD-263` on its
  second line, or `Fix LAD-263, then LAD-264`
- **THEN** Name reads `lad-263`

#### Scenario: Not a key
- **WHEN** the task holds no word of two or more capital Latin letters, `-` and digits with no
  letter or digit right before or after it (`xLAD-263 glued`, `LAD-263a`, `lad-263`, `L-1`), and
  Where is the folder `webapp`
- **THEN** Name reads `webapp`

#### Scenario: A word with a key's shape
- **WHEN** the task is `HTTP-2 support for the proxy`
- **THEN** Name reads `http-2`, which the human may change before the start

#### Scenario: No key
- **WHEN** Task is empty, or reads `Fix the login redirect after the session expires` or
  `Поправить вход`, and Where is the project `lado`'s repository `lado`
- **THEN** Name reads `lado`

#### Scenario: The name taken
- **WHEN** a session `lad-263` exists and the task starts with `LAD-263:`
- **THEN** Name reads `lad-263-2` and the note under Task says `Name: lad-263 exists already, so
  this one is lad-263-2.`

#### Scenario: Another place
- **WHEN** Task is empty and the human changes Where from `lado` to the folder `webapp`
- **THEN** Name reads `webapp` once the folder is checked

### Requirement: A typed name is kept as the session's title

A name the human typed SHALL stay when the task or the place changes and SHALL be checked again
for being taken; the start SHALL send its plain form as `name` and the typed text as `title`
when they differ, with the note `Name shown as “<title>” · in links and branches: <id>`; a text
with no plain form SHALL be the title of the automatic name. Clearing the field SHALL give the
automatic name back.

#### Scenario: A typed name
- **WHEN** the human types `Review Kao` in Name and starts the session
- **THEN** the request carries `name: "review-kao"` and `title: "Review Kao"`, and the task typed
  afterwards does not change Name

#### Scenario: Another script
- **WHEN** the human types `Вход после сессии` in Name
- **THEN** the start sends the automatic name as `name` and `Вход после сессии` as `title`

#### Scenario: Cleared
- **WHEN** the human empties Name while the task is `LAD-263 Fix the login redirect`
- **THEN** the field shows `lad-263` as its placeholder, and holds it again once the
  focus leaves the field

#### Scenario: A typed name that is taken
- **WHEN** the human types `review-kao` and a session `review-kao` is stopped in `lado`
- **THEN** Name has `aria-invalid="true"`, the note under Task says `Name: a session named
  review-kao exists (stopped, in lado).` with `Use review-kao-2` and no Resume, and the footer
  reads `To start: choose another name`

#### Scenario: Too long
- **WHEN** the human types 81 characters in Name
- **THEN** the note says `Name: at most 80 characters.` and the footer reads `To start: shorten
  the name`

### Requirement: Where shows a place on one line

Where's closed box and each Recent row SHALL show the place's icon, its name, then a muted
secondary on the same line: a project's repository `in project <title>`, a folder its path, New
empty folder the workspace, Clone from URL none; the secondary SHALL be cut first, keeping about
12 characters, then the name. The box SHALL carry `<name> — <secondary>` as its tooltip.

#### Scenario: A project's repository on a phone
- **WHEN** Where is the repository `customer-portal-frontend` of the project `Northwind Traders`
  in a window 390 px wide
- **THEN** the box is one line, the name and the start of `in project Nor…` both showing, cut
  with an ellipsis

#### Scenario: A short pair
- **WHEN** Where is New empty folder in a window 390 px wide
- **THEN** the box reads `New empty folder ~/workspace` whole, on one line

### Requirement: A kit chip keeps its look while Where changes

While the window asks for the kit list of a new place, Kits SHALL show the chips, and
`+ Add kit` its kits, by the last kit list the window got: each chip's version, the
strike-through and problem of an invalid kit. The answer for the new place SHALL then replace
it. A failed ask SHALL show its error at once and drop the last kit list: the chips then show
their names alone until a later ask answers.

#### Scenario: Back to Other folder…
- **WHEN** the window shows the kit chip `default 0.1.0` and the human picks `Project…` and then
  `Other folder…` in Where on a 390×844 screen
- **THEN** the chip keeps reading `default 0.1.0`, and a tap 5 px outside the drawn × removes
  the kit

#### Scenario: The next place's answer is late
- **WHEN** the kit list of the new place has not answered yet
- **THEN** the chip still reads `default 0.1.0`, and once the answer comes the chip follows it

#### Scenario: The next place's ask fails
- **WHEN** the kit list of the new place fails
- **THEN** its error shows in Team, the chip reads `default` without a version, and `+ Add kit`
  offers no kit until a later ask answers

### Requirement: A draft without a chosen place opens on the last place

A New session window opened with a draft whose place nobody chose (it was closed before the
recent places came) SHALL set Where on the last place when the recent places come, as a window
without a draft does, and keep the draft's Task and Team.

#### Scenario: Closed before the recent places came
- **WHEN** the recent places answer after 3 s, the human opens New session, types a task,
  presses Esc before the answer, and opens New session again
- **THEN** Where shows the last place once the recent places come, Task holds the text, and
  every later opening shows the last place too

### Requirement: Every place where nobody signs shows the note of a missing author

The New session window SHALL show the note of a missing author, with the start button off and
`set the commit author` in the footer, wherever nobody would sign the new session's agents'
commits: a repository's folder (in place of `✓ Ready`), a project's repository, and Clone
from URL (with the URL as the clone's remote, before the clone), as for New empty folder.
`GET /api/project-launch` and `GET /api/clone-target` SHALL carry `commit_author` as
`GET /api/folders` does.

#### Scenario: A recent repository nobody signs
- **WHEN** neither LADO nor git knows an author and the window opens on the recent place
  `~/workspace/webapp`, a repository without its own author
- **THEN** under Where stand `Branch main` and the note, no `✓ Ready`; **Start in webapp** is
  off and the footer reads `To start: set the commit author.`

#### Scenario: The repository's own author
- **WHEN** the repository's own git config names `Ann Lee <ann@example.com>` and nobody else
  signs
- **THEN** the window shows `✓ Ready · branch main` and no note

#### Scenario: A project's repository
- **WHEN** the window starts in the project `shop`'s repository `api` and neither the project,
  a git server of its remote, LADO nor git has an author
- **THEN** the note stands under the repository and **Start in Shop** is off

#### Scenario: Clone from URL
- **WHEN** Clone from URL has `https://github.com/acme/site.git` and nobody would sign the
  clone's commits
- **THEN** the note stands under Clone into and **Clone and start in site** is off, before
  any clone

### Requirement: The note of a missing author checks its own place again

Check again, and the window coming back to the front, SHALL ask the place's own check again;
once somebody signs, the window SHALL show `✓ Ready · branch X` (a clone: its target's note)
with `✓ Agents commit as <name> <<email>>.` and turn the start on. An author found SHALL count
only for the place it was found for.

#### Scenario: The author set in another tab
- **WHEN** the human sets LADO's author in Settings → Git servers and comes back to the window
  on `~/workspace/webapp`
- **THEN** the note gives way to `✓ Ready · branch main` and `✓ Agents commit as <name>
  <<email>>.`, and **Start in webapp** is on

#### Scenario: Another place after a found author
- **WHEN** an author was found for one place and the human picks another place nobody signs
- **THEN** the other place shows the note and the start is off

### Requirement: The Resume window shows the note of a missing author

When nobody signs the session's agents' commits at its place, the Resume window SHALL show
the note of a missing author under Where, keep **Resume <name>** off and read `To start: set
the commit author.` in its footer. It SHALL ask the place's own check (`GET /api/folders`; a
project's session: `GET /api/project-launch`) when it opens, at Check again and on coming
back to the front; once somebody signs, it SHALL show `✓ Agents commit as <name>
<<email>>.` and turn the button on.

#### Scenario: A stopped session nobody signs
- **WHEN** neither LADO nor git knows an author and the human opens Resume for the stopped
  session `webapp`, whose repository has no author of its own
- **THEN** under Where stands `Agents need a name and email to sign their commits, and none
  is set yet.` with **Set it in Settings ↗** and **Check again**, **Resume webapp** is off and
  the footer reads `To start: set the commit author.`

#### Scenario: A session of a project
- **WHEN** the stopped session `shop-api` of the project `shop` is resumed, and only the
  project has an author
- **THEN** the window shows no note and **Resume shop-api** is on

#### Scenario: The author set meanwhile
- **WHEN** the note shows, the human saves LADO's author in Settings → Git servers in
  another tab and comes back
- **THEN** the window shows `✓ Agents commit as <name> <<email>>.` and **Resume webapp** is
  on

#### Scenario: Somebody signs from the start
- **WHEN** the session's repository has its own `user.name` and `user.email`
- **THEN** the Resume window shows no note about the author
