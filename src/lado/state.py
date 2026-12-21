"""Persistent state: sessions, agents, their message inbox and events, in one SQLite file.

Several processes use it at once (the CLI, one MCP server and hooks per agent), so every
call opens its own short-lived connection and SQLite does the locking; inside
`transaction()` (a hook event's) the calls of its thread share its one, and inside
`kept_connection()` (a session's passes) one kept for the block.
"""

import datetime
import json
import operator
import os
import re
import sqlite3
import sys
import threading
import time
import urllib.parse
import uuid
from collections import Counter, defaultdict
from collections.abc import Callable, Collection, Iterator, Sequence
from contextlib import closing, contextmanager, suppress
from contextvars import ContextVar
from dataclasses import asdict, astuple, dataclass, field, replace
from pathlib import Path
from typing import IO

from lado import lado_home
from lado.flows import IDENTIFIER

# `lado update` of a later LADO reads this line from this release's wheel to learn the schema
# it knows (update.release_schema): keep its form, `SCHEMA_VERSION = <N>` on a line of its own.
SCHEMA_VERSION = 47

# The seconds a connection waits on a locked lado.db before it fails (every sqlite3.connect
# here); a loop's pass may spend that much on one call, so a stop waits for it too
# (loop.stop_ceiling).
BUSY_TIMEOUT = 10

# What happened to an agent, for `lado log`. Before version 6 events had no run column.
EVENTS = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session TEXT NOT NULL REFERENCES sessions(name) ON DELETE CASCADE,
    agent TEXT NOT NULL,
    kind TEXT NOT NULL,  -- spawned | status | finished | flow_start | flow | ...
    detail TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%f', 'now'))  -- UTC
)"""
EVENTS_RUN = "ALTER TABLE events ADD COLUMN run TEXT"  # the flow run the event is about
AGENTS_RUN = "ALTER TABLE agents ADD COLUMN run TEXT"  # the flow run a worker works for

# Flow runs (lado.runs). Their transitions are events with the run's name.
RUNS = """
CREATE TABLE IF NOT EXISTS runs (
    session TEXT NOT NULL REFERENCES sessions(name) ON DELETE CASCADE,
    name TEXT NOT NULL,  -- <flow>/<slug>
    flow TEXT NOT NULL,
    snapshot TEXT NOT NULL,  -- JSON: the flow as it was when the run started
    kit TEXT NOT NULL,  -- JSON: name, version and source of the flow's kit
    task TEXT NOT NULL,
    state TEXT NOT NULL,
    visits TEXT NOT NULL DEFAULT '{}',  -- JSON: state -> times entered
    status TEXT NOT NULL,  -- active | waiting | ended | cancelled
    reason TEXT NOT NULL DEFAULT '',  -- why it waits for the human, or was cancelled
    note TEXT NOT NULL DEFAULT '',  -- the previous step's note: one line
    note_body TEXT NOT NULL DEFAULT '',
    worktree TEXT NOT NULL,
    branch TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%f', 'now')),
    PRIMARY KEY (session, name)
)"""

# Questions to the human from waiting runs (lado.runs). A run has at most one open gate.
GATES = """
CREATE TABLE IF NOT EXISTS gates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session TEXT NOT NULL REFERENCES sessions(name) ON DELETE CASCADE,
    run TEXT NOT NULL,
    state TEXT NOT NULL,  -- the gate state, or the state a loop limit kept the run out of
    kind TEXT NOT NULL,  -- approval | choice | loop
    question TEXT NOT NULL,
    options TEXT NOT NULL,  -- JSON list of the answers the human can give
    note TEXT NOT NULL DEFAULT '',  -- the note of the step that led here
    note_body TEXT NOT NULL DEFAULT '',
    answer TEXT,  -- an option, or how the gate was closed otherwise; NULL while open
    comment TEXT NOT NULL DEFAULT '',
    answered_by TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%f', 'now')),
    answered_at TEXT
)"""
GATES_OPEN = (
    "CREATE UNIQUE INDEX IF NOT EXISTS gates_open ON gates (session, run) WHERE answer IS NULL"
)
# When `lado stop` stopped the session; NULL while it runs. A stopped session keeps its
# history and open runs until `lado start` resumes it or `lado forget` drops it.
SESSIONS_STOPPED = "ALTER TABLE sessions ADD COLUMN stopped_at TEXT"
# The language the human writes in, e.g. "ru": the run's notes are written in it. '' for
# none given.
RUNS_LANGUAGE = "ALTER TABLE runs ADD COLUMN language TEXT NOT NULL DEFAULT ''"
# How often a message was typed into its recipient's window (lado.runtime.sweep).
MESSAGES_ATTEMPTS = "ALTER TABLE messages ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0"
MESSAGES_FAILED = "ALTER TABLE messages ADD COLUMN failed_at REAL"  # when sweep gave it up
# When the agent's latest hook ran (time.time()); 0 for none yet.
AGENTS_SEEN = "ALTER TABLE agents ADD COLUMN seen_at REAL NOT NULL DEFAULT 0"
# Every note a run's step reported, with the state it was reported from: the run's record
# of its steps (the UI's Flows tab). Kept from version 11 on.
NOTES = """
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session TEXT NOT NULL REFERENCES sessions(name) ON DELETE CASCADE,
    run TEXT NOT NULL,
    state TEXT NOT NULL,  -- where the run was, or the gate a loop limit asked at
    kind TEXT NOT NULL,  -- report | override
    summary TEXT NOT NULL,  -- one line
    body TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%f', 'now'))  -- UTC
)"""
# A note is the record of the step that reported it, from version 15 on: who reported it,
# the outcome and the state the outcome leads to. When a loop limit kept the run out of
# `target`, the run waits before it at a loop gate, the run's next note. '' in notes from
# before, and the outcome of the human's flow-set.
NOTES_STEP = [
    "ALTER TABLE notes ADD COLUMN actor TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE notes ADD COLUMN outcome TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE notes ADD COLUMN target TEXT NOT NULL DEFAULT ''",
]
# The request a waiting agent waits for the human to answer (a provider's id for it, see
# lado.hooks), from version 16 on; NULL when it waits for none in particular or does not
# wait. Only an answer to that request ends the wait (`resume`).
AGENTS_WAITING_FOR = "ALTER TABLE agents ADD COLUMN waiting_for TEXT"
# Kit marketplaces (lado.marketplaces), from version 17 on: git repositories that list kits
# by name. They belong to no session. The official one is a row like the others, made with
# the table, but has no url (its address is lado.marketplaces.OFFICIAL_URL) and is never
# removed, only disabled.
MARKETPLACES = """
CREATE TABLE IF NOT EXISTS marketplaces (
    name TEXT PRIMARY KEY,
    url TEXT,  -- NULL for the official one
    enabled INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT  -- UTC: when its clone was last brought up to date; NULL for never
)"""
OFFICIAL_MARKETPLACE = "official"
MARKETPLACES_OFFICIAL = (
    f"INSERT OR IGNORE INTO marketplaces (name) VALUES ('{OFFICIAL_MARKETPLACE}')"
)
# The kits the user installed (lado.kits, `lado kits add`), from version 18 on: a kit from
# git by its address, version tag and the tag's commit at install time (its clone's folder
# is gitcache.clone_dir(address, tag), not kept), or a folder read in place. They belong to
# no session.
KITS = """
CREATE TABLE IF NOT EXISTS kits (
    name TEXT PRIMARY KEY,  -- the name in its kit.yaml
    address TEXT,  -- a kit from git: its address, tag and commit; NULL for a folder
    tag TEXT,
    "commit" TEXT,
    folder TEXT,  -- a folder kit's absolute path; NULL for a kit from git
    marketplace TEXT,  -- the marketplace it was added from (-m), kept when that one goes
    installed_at TEXT NOT NULL DEFAULT (datetime('now')),  -- UTC
    updated_at TEXT,  -- UTC: its latest `lado kits update`; NULL for never
    CHECK ((address IS NULL) <> (folder IS NULL)),
    CHECK ((address IS NULL) = (tag IS NULL) AND (address IS NULL) = ("commit" IS NULL))
)"""
# The change journal, from version 12 on: one row for each insert, update and delete of the
# tables the UI shows, written by triggers in the writer's own transaction, so a change by
# any process (CLI, hooks, MCP server, session loop) is in it. The UI server reads it
# (lado.server.feed). `key` names the row in its session: an agent's or run's name, a
# message's, gate's or note's id, '' for the session itself.
CHANGES = """
CREATE TABLE IF NOT EXISTS changes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,  -- the table: sessions | agents | messages | runs | gates | notes | ...
    session TEXT NOT NULL,
    key TEXT NOT NULL,
    op TEXT NOT NULL  -- insert | update | delete
)"""
CHANGES_KEPT = 100_000  # the journal keeps the latest changes; an older position gets reset
CHANGES_TRIM = f"""
CREATE TRIGGER IF NOT EXISTS changes_trim AFTER INSERT ON changes BEGIN
    DELETE FROM changes WHERE id <= NEW.id - {CHANGES_KEPT};
END"""
# Each table with the expression of its key.
JOURNALED = {
    "sessions": "''",
    "agents": "{row}.name",
    "messages": "{row}.id",
    "runs": "{row}.name",
    "gates": "{row}.id",
    "notes": "{row}.id",
    "events": "{row}.id",  # from version 14 on: run events only (RUN_EVENT)
    "marketplaces": "{row}.name",  # from version 17 on
    "kits": "{row}.name",  # from version 18 on
    "artifacts": "{row}.id",  # from version 21 on
    "artifact_records": "{row}.id",  # from version 21 on
}
# The session of a change, where it is not the row's session column: a session is its own,
# a marketplace or an installed kit belongs to none ('').
JOURNAL_SESSION = {"sessions": "{row}.name", "marketplaces": "''", "kits": "''"}
ALL_OPS = ("insert", "update", "delete")
# The writes of a table that are recorded, where not all are: an event is never changed,
# and goes only with its session.
JOURNALED_OPS = {"events": ("insert",)}
# Every hook sets agents.seen_at, which the UI does not show: an update that changes it is
# not a change. Only `seen` writes seen_at, and nothing else with it; so the condition names
# no other column, and a column added later is recorded without a new trigger (a trigger
# stays in lado.db as it was made).
AGENTS_CHANGED = "OLD.seen_at IS NEW.seen_at"
# Only a flow run's events are shown as such (the feed's lines); an agent's status event
# would double the journal, as its agents row is recorded already. The condition, too,
# stays in lado.db as the trigger was made.
RUN_EVENT = "NEW.run IS NOT NULL"
# The condition of a trigger, where there is one.
JOURNAL_WHEN = {("agents", "update"): AGENTS_CHANGED, ("events", "insert"): RUN_EVENT}


def _journal_trigger(table: str, op: str) -> str:
    row = "OLD" if op == "delete" else "NEW"
    when = f" WHEN {JOURNAL_WHEN[table, op]}" if (table, op) in JOURNAL_WHEN else ""
    key = JOURNALED[table].format(row=row)
    session = JOURNAL_SESSION.get(table, "{row}.session").format(row=row)
    return (
        f"CREATE TRIGGER IF NOT EXISTS changes_{table}_{op} AFTER {op.upper()} ON {table}"
        f"{when} BEGIN INSERT INTO changes (kind, session, key, op)"
        f" VALUES ('{table}', {session}, CAST({key} AS TEXT), '{op}'); END"
    )


def _journal_triggers(table: str) -> list[str]:
    return [_journal_trigger(table, op) for op in JOURNALED_OPS.get(table, ALL_OPS)]


# The journal as version 12 made it: its tables are fixed here, so that migration step
# stays as it was when a table is journaled later; and the run events version 14 added.
JOURNALED_V12 = ("sessions", "agents", "messages", "runs", "gates", "notes")
JOURNAL = [
    CHANGES,
    CHANGES_TRIM,
    *(trigger for t in JOURNALED_V12 for trigger in _journal_triggers(t)),
]
EVENTS_JOURNAL = _journal_triggers("events")
MARKETPLACES_TABLE = [MARKETPLACES, MARKETPLACES_OFFICIAL, *_journal_triggers("marketplaces")]
KITS_TABLE = [KITS, *_journal_triggers("kits")]
# How a message was handed over to its recipient, from version 19 on: typed into its window
# or carried on in its turn-end hook's output (TYPED, HOOK_OUTPUT; lado.runtime.hand_over),
# and from 0.45.0 on in the result of its own call of a LADO tool (TOOL_RESULT, delivered
# at once; lado.runtime.take_mid_turn). NULL while it is pending, and for one handed over
# another way (a message to the human, the first input of a LADO before 0.30.1). Each
# channel has its own confirmation and its own sweep rule (lado.runtime._plan).
MESSAGES_CHANNEL = "ALTER TABLE messages ADD COLUMN channel TEXT"
# Resuming an agent whose turn ended on an error that passes by itself (lado.hooks), from
# version 20 on: when LADO tells it to go on (NULL for nothing planned; only while it is
# idle, any other status drops it), and how many times it was told so since its last turn
# that did not end on such an error.
AGENTS_RESUME = [
    "ALTER TABLE agents ADD COLUMN resume_at REAL",
    "ALTER TABLE agents ADD COLUMN resumes INTEGER NOT NULL DEFAULT 0",
]
# Artifacts of the local store (lado.artifacts_local), from version 21 on: named documents of
# a session, each in a scope (a run's name, '' for the session's), and their records, one per
# write; a record's content is a file named by its hash under LADO_HOME/artifacts. Only
# lado.artifacts_local uses these tables, through the functions below. No foreign key to
# sessions: forgetting a session removes its artifacts through the store (remove_session),
# as any store must do it.
ARTIFACTS = """
CREATE TABLE IF NOT EXISTS artifacts (
    id TEXT PRIMARY KEY,  -- uuid4 hex
    session TEXT NOT NULL,
    scope TEXT NOT NULL,  -- the run's name, '' for the session's
    name TEXT NOT NULL,
    title TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%f', 'now')),  -- UTC
    created_by TEXT NOT NULL,
    UNIQUE (session, scope, name)
)"""
ARTIFACT_RECORDS = """
CREATE TABLE IF NOT EXISTS artifact_records (
    id TEXT PRIMARY KEY,  -- uuid4 hex
    artifact TEXT NOT NULL REFERENCES artifacts(id) ON DELETE CASCADE,
    session TEXT NOT NULL,  -- the artifact's, for the journal
    seq INTEGER NOT NULL,  -- 1, 2, ...: the latest record has the highest
    hash TEXT NOT NULL,  -- sha256 hex of the content
    size INTEGER NOT NULL,
    media_type TEXT NOT NULL,
    author TEXT NOT NULL,
    run TEXT,  -- in a run's scope: the run, its state and that state's visit; else NULL
    state TEXT,
    visit INTEGER,
    summary TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%f', 'now')),  -- UTC
    UNIQUE (artifact, seq)
)"""
# What a message or a note has attached: the artifact and the record it was at then, as the
# store's opaque ids (no foreign key to the store's tables). Not journaled yet.
ATTACHMENTS = """
CREATE TABLE IF NOT EXISTS attachments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    message INTEGER REFERENCES messages(id) ON DELETE CASCADE,
    note INTEGER REFERENCES notes(id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    artifact TEXT NOT NULL,
    record TEXT NOT NULL,
    CHECK ((message IS NULL) <> (note IS NULL))
)"""
JOURNALED_V21 = ("artifacts", "artifact_records")
ARTIFACTS_TABLES = [
    ARTIFACTS,
    ARTIFACT_RECORDS,
    ATTACHMENTS,
    *(trigger for t in JOURNALED_V21 for trigger in _journal_triggers(t)),
]
# The note that led to a gate, from version 22 on: written before the gate in the same
# transaction (update_run). The gate's note and note_body stay a copy of its text; its
# attachments and whether a needed note is that one go by this id. NULL in older gates
# and in those of a run whose step reported no note.
GATES_NOTE = "ALTER TABLE gates ADD COLUMN note_id INTEGER REFERENCES notes(id)"
# When the turn-end hook that carried a message in its output (HOOK_OUTPUT) printed it,
# from version 24 on: written right after the print, only for a provider whose CLI takes
# what a finished turn-end hook printed (Capabilities.output_taken_when_printed). NULL
# while not printed, and for every other message. The sweep's wait for such a message goes
# by it (lado.runtime._plan).
MESSAGES_PRINTED = "ALTER TABLE messages ADD COLUMN printed_at REAL"
# Whether the agent's role is read-only (`read_only: true` in its kit), from version 25 on:
# written at its launch, as the role does not change while it runs. Its hooks check the
# repository at each turn (lado.fingerprint) and its `lado mcp` hides LADO's command tools.
AGENTS_READ_ONLY = "ALTER TABLE agents ADD COLUMN read_only INTEGER NOT NULL DEFAULT 0"
# The lead's recommendation on a gate or on another agent's question to the human, from
# version 26 on (lado.runtime.recommend): its state (NULL: never asked; REC_ASKED,
# REC_GIVEN, REC_MISSING), its text, the option it recommends (NULL for none), whether the
# lead disagrees with the agent whose report led there or who asks, when it was given (UTC),
# and the id of the message from LADO that asked for it (NULL for none: a notice in a
# tool's result). On messages only a question's are used.
RECOMMENDATION = [
    f"ALTER TABLE {table} ADD COLUMN {column}"
    for table in ("gates", "messages")
    for column in (
        "recommendation_state TEXT",
        "recommendation TEXT NOT NULL DEFAULT ''",
        "recommended_choice TEXT",
        "recommendation_disagrees INTEGER NOT NULL DEFAULT 0",
        "recommended_at TEXT",
        "recommendation_request INTEGER",
    )
]

# The human in messages, from version 13 on: an agent's question to the human (ask_human)
# and its outcome, the answer to it, and whether an agent replied to the human's message.
MESSAGES_HUMAN = [
    "ALTER TABLE messages ADD COLUMN kind TEXT NOT NULL DEFAULT 'message'",  # | question
    # A question's: JSON list of the choices, or NULL for none; whether the human may answer
    # in their own words; open | answered | dismissed | closed; the id of the answer.
    "ALTER TABLE messages ADD COLUMN choices TEXT",
    "ALTER TABLE messages ADD COLUMN free_answer INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE messages ADD COLUMN question_state TEXT",
    "ALTER TABLE messages ADD COLUMN answered_by INTEGER",
    # An answer's or dismissal's: the question's id, and the choice taken, if one was.
    "ALTER TABLE messages ADD COLUMN reply_to INTEGER",
    "ALTER TABLE messages ADD COLUMN choice TEXT",
    # The human's message to an agent: NULL until the turn it started ends, then replied
    # or missing (the agent wrote nothing to the human: it replied only in its terminal).
    "ALTER TABLE messages ADD COLUMN reply_state TEXT",
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    name TEXT PRIMARY KEY,
    repo TEXT NOT NULL,
    permission_mode TEXT,
    provider TEXT NOT NULL DEFAULT 'claude',  -- default for the session's agents
    kits TEXT NOT NULL DEFAULT '["default"]',  -- JSON list of kit names
    switched_off TEXT NOT NULL DEFAULT '[]',  -- JSON list of "agent:x", "skill:y", "mcp:z"
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS agents (
    session TEXT NOT NULL REFERENCES sessions(name) ON DELETE CASCADE,
    name TEXT NOT NULL,
    role TEXT NOT NULL,  -- the agent's name in the session's kits
    cwd TEXT NOT NULL,
    branch TEXT,
    task TEXT,
    status TEXT NOT NULL,
    instance TEXT NOT NULL,  -- new on every launch; hooks of older launches are ignored
    provider TEXT NOT NULL DEFAULT 'claude',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (session, name)
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session TEXT NOT NULL REFERENCES sessions(name) ON DELETE CASCADE,
    sender TEXT NOT NULL,
    recipient TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',  -- one line; '' in messages from before version 5
    body TEXT NOT NULL DEFAULT '',  -- the full text, read with read_messages; '' for none
    state TEXT NOT NULL DEFAULT 'pending',  -- pending | sent | delivered | read | dropped | failed
    sent_at REAL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""
SCHEMA += (
    ";\n".join(
        [
            EVENTS,
            EVENTS_RUN,
            AGENTS_RUN,
            RUNS,
            GATES,
            GATES_OPEN,
            SESSIONS_STOPPED,
            RUNS_LANGUAGE,
            MESSAGES_ATTEMPTS,
            MESSAGES_FAILED,
            AGENTS_SEEN,
            NOTES,
            *JOURNAL,
            *MESSAGES_HUMAN,
            *EVENTS_JOURNAL,
            *NOTES_STEP,
            AGENTS_WAITING_FOR,
            *MARKETPLACES_TABLE,
            *KITS_TABLE,
            MESSAGES_CHANNEL,
            *AGENTS_RESUME,
            *ARTIFACTS_TABLES,
            GATES_NOTE,
            MESSAGES_PRINTED,
            AGENTS_READ_ONLY,
            *RECOMMENDATION,
        ]
    )
    + ";\n"
)

SUMMARY_LIMIT = 200  # characters in a message summary


def closed_runs_without_needs(db: sqlite3.Connection) -> None:
    """Version 23: a flow names the artifacts a state reads (`reads`), no longer the states
    whose notes it needs (`needs`, refused since). An ended or cancelled run's snapshot drops
    `needs`, so its history reads again; an open run's stays as it is and shows its problem
    (only flow_cancel moves it), and so does a snapshot that is not a flow's JSON."""
    rows = db.execute(
        "SELECT session, name, snapshot FROM runs WHERE status IN ('ended', 'cancelled')"
    ).fetchall()
    for session, name, snapshot in rows:
        try:
            data = json.loads(snapshot)
        except ValueError:
            continue
        found = data.get("states") if isinstance(data, dict) else None
        if not isinstance(found, dict):
            continue
        states = [s for s in found.values() if isinstance(s, dict) and "needs" in s]
        for raw in states:
            del raw["needs"]
        if states:
            db.execute(
                "UPDATE runs SET snapshot = ? WHERE session = ? AND name = ?",
                (json.dumps(data), session, name),
            )


# Statements that upgrade a database from the version in the key to the next one.
MIGRATIONS = {
    1: [
        "ALTER TABLE sessions ADD COLUMN provider TEXT NOT NULL DEFAULT 'claude'",
        "ALTER TABLE agents ADD COLUMN provider TEXT NOT NULL DEFAULT 'claude'",
    ],
    2: [
        """ALTER TABLE sessions ADD COLUMN kits TEXT NOT NULL DEFAULT '["default"]'""",
        "ALTER TABLE sessions ADD COLUMN switched_off TEXT NOT NULL DEFAULT '[]'",
    ],
    3: [EVENTS],
    # Before version 5 a message was one text, typed in full: a delivered one was read.
    4: [
        "ALTER TABLE messages RENAME COLUMN text TO body",
        "ALTER TABLE messages ADD COLUMN summary TEXT NOT NULL DEFAULT ''",
        "UPDATE messages SET state = 'read' WHERE state = 'delivered'",
    ],
    5: [AGENTS_RUN, EVENTS_RUN, RUNS],
    6: [GATES, GATES_OPEN],
    7: [SESSIONS_STOPPED],
    8: [RUNS_LANGUAGE],
    9: [MESSAGES_ATTEMPTS, MESSAGES_FAILED, AGENTS_SEEN],
    10: [NOTES],
    11: JOURNAL,
    12: MESSAGES_HUMAN,
    13: EVENTS_JOURNAL,
    14: NOTES_STEP,
    15: [AGENTS_WAITING_FOR],
    16: MARKETPLACES_TABLE,
    17: KITS_TABLE,
    18: [MESSAGES_CHANNEL],
    19: AGENTS_RESUME,
    20: ARTIFACTS_TABLES,
    21: [GATES_NOTE],
    22: [closed_runs_without_needs],
    23: [MESSAGES_PRINTED],
    24: [AGENTS_READ_ONLY],
    25: RECOMMENDATION,
    # 26: the usage table, below with its event kinds (USAGE).
}

# Agent statuses. Hooks move an agent between them; see lado.hooks.
STARTING = "starting"
BUSY = "busy"
IDLE = "idle"
# Its turn ended, but work it started still runs (Event.background): it takes input as idle.
BACKGROUND = "background"
WAITING = "waiting"  # waiting for the human, e.g. a permission prompt
STOPPED = "stopped"
# The statuses that take input: a queue is handed over, a planned resume holds and is told,
# and a message typed in that no prompt held goes back to the queue only in these. The one
# way to ask, in Python (accepts_input) and in SQL (ACCEPTS_INPUT_SQL, on `status`).
ACCEPTS_INPUT = (IDLE, BACKGROUND)
ACCEPTS_INPUT_SQL = f"status IN ({', '.join(repr(s) for s in ACCEPTS_INPUT)})"


def accepts_input(status: str) -> bool:
    return status in ACCEPTS_INPUT


LADO = "lado"  # the sender of LADO's own messages and the actor of its own events
HUMAN = "human"  # the human as a participant of messages: no agent, no window
RESERVED = frozenset({LADO, HUMAN})  # senders of messages that no agent may be named
LEAD = "supervisor"  # the lead's agent name (lado.runtime.SUPERVISOR)

# Message states. A message typed into an agent's window is only "sent" until the agent's
# prompt-submit hook confirms it, or the agent reads it (read_messages); a modal dialog in
# the TUI can swallow the text.
PENDING = "pending"
SENT = "sent"
DELIVERED = "delivered"
READ = "read"  # its recipient got the body with read_messages
DROPPED = "dropped"  # its recipient was finished or stopped before it got (or read) it
FAILED = "failed"  # typed again and again, never confirmed (lado.runtime.sweep)
# The channels a sent message went by (messages.channel).
TYPED = "typed"  # typed into the window; confirmed by its line in a prompt-submit hook
# Carried on in the turn-end hook's output; confirmed by its line in a prompt-submit hook,
# or by the next turn's end that says the turn went on from that output (lado.hooks).
HOOK_OUTPUT = "hook_output"
# Carried in the result of a call of a LADO MCP tool by the recipient, mid-turn
# (lado.runtime.take_mid_turn); confirmed by being in that result: delivered at once.
TOOL_RESULT = "tool_result"
# A message with more than its line, which its recipient reads with read_messages: a body,
# or artifacts attached (from version 21 on). The one condition for both (in a statement on
# `messages`).
TO_READ = "(body != '' OR EXISTS (SELECT 1 FROM attachments WHERE message = messages.id))"
# What an agent has not received yet: messages not delivered, and those to read not read.
# When the agent is finished or stopped, they are dropped: a new agent of the same name
# starts fresh. The human is no agent: their messages stay as they are.
UNRECEIVED = f"(state IN (?, ?, ?) OR (state = ? AND {TO_READ})) AND recipient != ?"
UNRECEIVED_ARGS = (PENDING, SENT, FAILED, DELIVERED, HUMAN)

# Event kinds.
SPAWNED = "spawned"  # detail: spawned_detail, "role <role>, kit <kit>, provider <provider>"


def spawned_detail(role: str, kit: str, provider: str) -> str:
    """A SPAWNED event's detail. The role's kit is in it from version 27 on (before:
    "role <role>, provider <provider>"); the usage table's trigger reads both forms
    (USAGE_TRIGGERS), so a change of this form is a migration of that trigger."""
    return f"role {role}, kit {kit}, provider {provider}"


def spawned_provider(detail: str) -> str | None:
    """The provider a SPAWNED event's detail names (spawned_detail), or None."""
    _, found, provider = detail.rpartition(", provider ")
    return provider if found and provider else None


STATUS = "status"  # detail: the new status
FINISHED = "finished"  # a worker was ended; detail: "merged" or "discarded"
MCP_READY = "mcp_ready"  # the agent's CLI listed LADO's MCP tools; detail: the launch (instance)
TURN_ERROR = "turn_error"  # its turn ended on an error (lado.hooks); detail: the error
# Its process ended by itself, not by LADO (agent_ended): its "stopped" status event follows;
# detail: why, e.g. "its CLI exited". The one source of why a stopped agent stopped.
ENDED = "ended"
# Its CLI asks the human something before any hook runs (block): written right after its
# "waiting" status event, before its window starts; detail: why and what the human does.
# Why it waits until its next "status" or "spawned" event (block_reasons).
BLOCKED = "blocked"
# A read-only agent's repository changed while its turn (lado.hooks, lado.fingerprint);
# detail: the changes, one per line.
REPO_CHANGED = "repo_changed"
# Its repository could not be checked at a turn's start or end; detail: why.
REPO_CHECK_FAILED = "repo_check_failed"
# Its hooks could not reach `lado server` and their events waited in its launch's queue
# (lado.server.agent_socket): once per outage; detail: how long, and the events lost.
SERVER_UNREACHABLE = "server_unreachable"
# LADO refuses the hooks of the agent's launch: its key is gone or its version not served
# (lado.agent_api.mark_refused); detail: the notice, why and the way out. The launch is
# marked refused until its next "spawned" event: nothing more is handed over to it, and a
# message to it fails at once (mark_refused, refused_reason).
HOOKS_REFUSED = "hooks_refused"
# Flow run events (lado.runs); their run column names the run.
FLOW_START = "flow_start"
FLOW = "flow"  # a transition; detail: flow_detail's "<from> -<outcome>-> <to>"
FLOW_END = "flow_end"
FLOW_CANCEL = "flow_cancel"
FLOW_SET = "flow_set"  # the human forced the run into a state
GATE_OPEN = "gate_open"  # the run waits for the human; detail: "#<id> <kind> at <state>: ..."
GATE_ANSWER = "gate_answer"  # the gate closed; detail: "#<id> <answer>[: <comment>]"
# How a gate is closed when the human gave no answer at it: its run was cancelled, or the
# human set the run past it (`lado flow-set`). A loop limit's `cancel` is an answer.
GATE_CANCELLED = "cancelled"
GATE_OVERRIDDEN = "overridden"
GATE_UNANSWERED = (GATE_CANCELLED, GATE_OVERRIDDEN)
# Session events, by LADO.
SESSION_STOP = "session_stop"  # detail: what was dropped
SESSION_RESUME = "session_resume"  # detail: what changed
# The supervisor's window opened on another model than the last time; detail: the model as its
# CLI was told it, "" for none. The agents' rows go at a stop: a resume reads here what the
# session last started on.
START_MODEL = "start_model"
# Its runtime was found gone at a stop or resume: created_at is the last sign of life
# (last_alive), not when it was found; the session_stop follows.
SESSION_GONE = "session_gone"
# The events that start and end the spans a session ran (runtime.session_time).
SPAN_EVENTS = (SESSION_RESUME, SESSION_STOP, SESSION_GONE)


def flow_detail(from_state: str, outcome: str, to_state: str) -> str:
    """A FLOW event's detail: the one writer of its form, which transition reads."""
    return f"{from_state} -{outcome}-> {to_state}"


_TRANSITION = re.compile(
    rf"({IDENTIFIER.pattern}) -({IDENTIFIER.pattern})-> ({IDENTIFIER.pattern})"
)


def transition(detail: str) -> tuple[str, str, str] | None:
    """A FLOW event's detail as (from, outcome, to), or None for any other text."""
    found = _TRANSITION.fullmatch(detail)
    return None if found is None else (found[1], found[2], found[3])


# Message kinds.
MESSAGE = "message"
QUESTION = "question"  # an agent's question to the human (ask_human)
# Question states: waiting for the human; answered or dismissed by them; closed when the
# agent that asked ended or was finished in a running session; stopped when its session
# stopped (older rows closed by a stop stay closed).
OPEN_QUESTION = "open"
ANSWERED = "answered"
DISMISSED = "dismissed"
CLOSED = "closed"
QUESTION_STOPPED = "stopped"
# Reply states of the human's message to an agent, set when the turn it started ends.
REPLIED = "replied"
# The agent wrote nothing to the human and got one reminder; decided by the turn after it.
REMINDED = "reminded"
MISSING = "missing"  # nothing after the reminder either: it replied only in its terminal
# States of the lead's recommendation on a gate or a question (RECOMMENDATION): LADO asked
# for it, the lead gave it, or the lead's turn (or the lead) ended without it. None: never
# asked.
REC_ASKED = "asked"
REC_GIVEN = "given"
REC_MISSING = "missing"

# Run statuses.
ACTIVE = "active"
WAITING = "waiting"  # for the human: a gate or a loop limit
ENDED = "ended"
CANCELLED = "cancelled"
OPEN = (ACTIVE, WAITING)

# The usage table, from version 27 on: one anonymous row per counted fact of LADO's work,
# which `lado stats` and the telemetry report count (usage_summary, usage_counts). Only
# USAGE_TRIGGERS write it, in the transaction that writes the fact, and the migration once
# from the rows kept then (usage_from_history). It belongs to no session, so forgetting one
# keeps its counts. A row never holds a session's or agent's name, a path or a text. A
# trigger stays in lado.db as it was made: a new count, or a change of what a trigger reads
# (spawned_detail's form, base.error_line's), is a migration step that makes it again.
USAGE = """
CREATE TABLE IF NOT EXISTS usage (
    kind TEXT NOT NULL,  -- USAGE_KINDS
    key TEXT,  -- a role or flow with its kit, a gate's kind or answer, an error's kind
    provider TEXT,  -- the agent CLI, of an agent's facts
    agrees INTEGER,  -- a gate's close: whether it is the lead's recommended choice; NULL: none
    created_at TEXT NOT NULL  -- UTC: the fact's own time
)"""
USAGE_TIME = "CREATE INDEX IF NOT EXISTS usage_time ON usage (created_at)"
USAGE_SESSION = "session"  # a session added
USAGE_RESUME = "resume"
USAGE_AGENT = "agent"  # key <role>@<kit> (<role>@? before version 27), with its provider
USAGE_AGENT_ENDED = "agent_ended"  # its process ended by itself; with its provider
USAGE_TURN_ERROR = "turn_error"  # key the error's kind, with the agent's provider
USAGE_RUN_START = "run_start"  # key <flow>@<kit>, as the run's end and cancel
USAGE_RUN_END = "run_end"
USAGE_RUN_CANCEL = "run_cancel"
USAGE_GATE_OPEN = "gate_open"  # key the gate's kind
USAGE_GATE_CLOSE = "gate_close"  # key its answer, or how it was closed otherwise
USAGE_QUESTION = "question"  # an agent's question to the human
USAGE_MESSAGE_FAILED = "message_failed"
USAGE_MESSAGE_DROPPED = "message_dropped"
USAGE_KINDS = (
    USAGE_SESSION,
    USAGE_RESUME,
    USAGE_AGENT,
    USAGE_AGENT_ENDED,
    USAGE_TURN_ERROR,
    USAGE_RUN_START,
    USAGE_RUN_END,
    USAGE_RUN_CANCEL,
    USAGE_GATE_OPEN,
    USAGE_GATE_CLOSE,
    USAGE_QUESTION,
    USAGE_MESSAGE_FAILED,
    USAGE_MESSAGE_DROPPED,
)
# The events counted, each with its usage kind.
USAGE_EVENTS = {
    SESSION_RESUME: USAGE_RESUME,
    SPAWNED: USAGE_AGENT,
    ENDED: USAGE_AGENT_ENDED,
    TURN_ERROR: USAGE_TURN_ERROR,
    FLOW_START: USAGE_RUN_START,
    FLOW_END: USAGE_RUN_END,
    FLOW_CANCEL: USAGE_RUN_CANCEL,
}
_RUN_EVENTS = (FLOW_START, FLOW_END, FLOW_CANCEL)


def _sql_list(values: Sequence[str]) -> str:
    return ", ".join(f"'{v}'" for v in values)


def _spawned_sql(row: str) -> tuple[str, str]:
    """The role with its kit and the provider of a SPAWNED event's detail, in SQL on the
    row `row`: spawned_detail's form, or the one before version 27, whose role is keyed with
    the kit `?`, as its kit was not recorded. No provider: NULL, as spawned_provider."""
    detail = f"{row}.detail"
    kit_at, provider_at = f"instr({detail}, ', kit ')", f"instr({detail}, ', provider ')"
    end = f"length({detail}) + 1"
    role_end = (
        f"CASE WHEN {kit_at} > 0 THEN {kit_at} WHEN {provider_at} > 0 THEN {provider_at}"
        f" ELSE {end} END"
    )
    kit_end = f"CASE WHEN {provider_at} > {kit_at} THEN {provider_at} ELSE {end} END"
    kit = (
        f"CASE WHEN {kit_at} > 0 THEN substr({detail}, {kit_at} + 6, {kit_end} - {kit_at} - 6)"
        " ELSE '?' END"
    )
    key = f"substr({detail}, 6, {role_end} - 6) || '@' || {kit}"
    provider = (
        f"CASE WHEN {provider_at} > 0 THEN nullif(substr({detail}, {provider_at} + 11), '') END"
    )
    return key, provider


def _events_select(row: str) -> str:
    """kind, key, provider, agrees and time of a counted event `row`. An agent's provider
    is its latest spawn's (the agent may be forgotten since, as a stop does); a run's flow
    is keyed with the run's kit."""
    kind = (
        f"CASE {row}.kind "
        + " ".join(f"WHEN '{event}' THEN '{usage}'" for event, usage in USAGE_EVENTS.items())
        + " END"
    )
    role, provider_of_row = _spawned_sql(row)
    _, provider_of_spawn = _spawned_sql("s")
    detail = f"{row}.detail"
    error_kind = (
        f"CASE WHEN instr({detail}, ': ') > 0 THEN substr({detail}, 1, instr({detail}, ': ') - 1)"
        f" ELSE {detail} END"
    )
    flow = (
        "(SELECT r.flow || '@' || coalesce(json_extract(r.kit, '$.name'), '?') FROM runs r"
        f" WHERE r.session = {row}.session AND r.name = {row}.run)"
    )
    agent_provider = (
        f"(SELECT {provider_of_spawn} FROM events s WHERE s.session = {row}.session"
        f" AND s.agent = {row}.agent AND s.kind = '{SPAWNED}' AND s.id < {row}.id"
        " ORDER BY s.id DESC LIMIT 1)"
    )
    key = (
        f"CASE WHEN {row}.kind = '{SPAWNED}' THEN {role}"
        f" WHEN {row}.kind = '{TURN_ERROR}' THEN {error_kind}"
        f" WHEN {row}.kind IN ({_sql_list(_RUN_EVENTS)}) THEN {flow} END"
    )
    provider = (
        f"CASE WHEN {row}.kind = '{SPAWNED}' THEN {provider_of_row}"
        f" WHEN {row}.kind IN ('{ENDED}', '{TURN_ERROR}') THEN {agent_provider} END"
    )
    return f"{kind}, {key}, {provider}, NULL, {row}.created_at"


def _gate_close_select(row: str) -> str:
    """A gate's close agrees with the lead only as the human's answer: one closed by no
    answer (GATE_UNANSWERED) or with no recommended choice has no agreement."""
    agrees = (
        f"CASE WHEN {row}.recommended_choice IS NULL"
        f" OR {row}.answer IN ({_sql_list(GATE_UNANSWERED)}) THEN NULL"
        f" ELSE {row}.answer = {row}.recommended_choice END"
    )
    at = f"coalesce({row}.answered_at, {row}.created_at)"
    return f"'{USAGE_GATE_CLOSE}', {row}.answer, NULL, {agrees}, {at}"


def _plain_select(kind: str, at: str = "{row}.created_at") -> Callable[[str], str]:
    return lambda row: f"'{kind}', NULL, NULL, NULL, " + at.format(row=row)


_NOW = "strftime('%Y-%m-%d %H:%M:%f', 'now')"


@dataclass(frozen=True)
class _Counted:
    """One source of usage rows: the rows of `table` that `where` takes (on the row
    `{row}`) are each a fact, whose usage row `select` gives. Its trigger runs `on` its
    write, with `changed` (on OLD and NEW) besides for an update; the backfill takes the
    rows kept, with `kept` instead of `select` where the row keeps less than the live write
    knows."""

    name: str
    table: str
    on: str  # INSERT, or UPDATE OF <column>
    select: Callable[[str], str]
    where: str = ""
    changed: str = ""
    kept: Callable[[str], str] | None = None


USAGE_SOURCES = [
    _Counted("sessions", "sessions", "INSERT", _plain_select(USAGE_SESSION)),
    _Counted(
        "events",
        "events",
        "INSERT",
        _events_select,
        where=f"{{row}}.kind IN ({_sql_list(list(USAGE_EVENTS))})",
    ),
    _Counted(
        "gates_open",
        "gates",
        "INSERT",
        lambda row: f"'{USAGE_GATE_OPEN}', {row}.kind, NULL, NULL, {row}.created_at",
    ),
    _Counted(
        "gates_close",
        "gates",
        "UPDATE OF answer",
        _gate_close_select,
        where="{row}.answer IS NOT NULL",
        changed="OLD.answer IS NULL",
    ),
    _Counted(
        "questions",
        "messages",
        "INSERT",
        _plain_select(USAGE_QUESTION),
        where=f"{{row}}.kind = '{QUESTION}'",
    ),
    _Counted(
        "messages_failed",
        "messages",
        "UPDATE OF state",
        _plain_select(
            USAGE_MESSAGE_FAILED,
            "coalesce(strftime('%Y-%m-%d %H:%M:%f', {row}.failed_at, 'unixepoch'),"
            " {row}.created_at)",
        ),
        where=f"{{row}}.state = '{FAILED}'",
        changed="OLD.state IS NOT NEW.state",
    ),
    # A drop keeps no time of its own: live it is now, among the rows kept its message's.
    _Counted(
        "messages_dropped",
        "messages",
        "UPDATE OF state",
        _plain_select(USAGE_MESSAGE_DROPPED, _NOW),
        where=f"{{row}}.state = '{DROPPED}'",
        changed="OLD.state IS NOT NEW.state",
        kept=_plain_select(USAGE_MESSAGE_DROPPED),
    ),
]


def _usage_insert(select: str) -> str:
    return f"INSERT INTO usage (kind, key, provider, agrees, created_at) SELECT {select}"


def _usage_trigger(source: _Counted) -> str:
    conditions = [c for c in (source.where.format(row="NEW"), source.changed) if c]
    when = f" WHEN {' AND '.join(conditions)}" if conditions else ""
    return (
        f"CREATE TRIGGER IF NOT EXISTS usage_from_{source.name} AFTER {source.on}"
        f" ON {source.table}{when} BEGIN {_usage_insert(source.select('NEW'))}; END"
    )


USAGE_TRIGGERS = [_usage_trigger(source) for source in USAGE_SOURCES]


def usage_from_history(db: sqlite3.Connection) -> None:
    """Version 27: fill the usage table from the rows lado.db keeps, by the triggers'
    rules (USAGE_SOURCES), each fact with its own time. Run before the triggers are made."""
    for source in USAGE_SOURCES:
        select = (source.kept or source.select)("f")
        where = f" WHERE {source.where.format(row='f')}" if source.where else ""
        db.execute(_usage_insert(f"{select} FROM {source.table} AS f{where} ORDER BY f.rowid"))


SCHEMA += ";\n".join([USAGE, USAGE_TIME, *USAGE_TRIGGERS]) + ";\n"
MIGRATIONS[26] = [USAGE, USAGE_TIME, usage_from_history, *USAGE_TRIGGERS]

# A session's title, from version 28 on: a label for the human over its name, which stays
# its identifier (lado.runtime.set_title is the one rule of what it is). NULL: no title.
SESSIONS_TITLE = "ALTER TABLE sessions ADD COLUMN title TEXT"
SCHEMA += SESSIONS_TITLE + ";\n"
MIGRATIONS[27] = [SESSIONS_TITLE]

# From version 29: the session was stopped by its container's stop and is to be resumed at
# the container's start (lado.runtime.stop_for_container, resume_at_start). Any resume
# clears it, and so does giving up a resume (give_up_resume).
SESSIONS_RESUME_AT_START = (
    "ALTER TABLE sessions ADD COLUMN resume_at_start INTEGER NOT NULL DEFAULT 0"
)
SCHEMA += SESSIONS_RESUME_AT_START + ";\n"
MIGRATIONS[28] = [SESSIONS_RESUME_AT_START]

# From version 30: the run's event that a gate's closing wrote (a flow move, a flow_set or
# a flow_cancel), stored by update_run in the transaction that closes the gate. NULL while
# the gate is open, and for an older gate whose event was not found (gates_closed_events).
GATES_CLOSED_EVENT = "ALTER TABLE gates ADD COLUMN closed_event INTEGER REFERENCES events(id)"


def gates_closed_events(db: sqlite3.Connection) -> None:
    """Version 30: each gate closed before gets the event of its closing, by the order its
    transaction kept (update_run): the run's first event after the gate's gate_answer."""
    db.execute(
        "UPDATE gates SET closed_event = (SELECT min(e.id) FROM events AS e"
        " WHERE e.session = gates.session AND e.run = gates.run AND e.id > ("
        "  SELECT min(a.id) FROM events AS a WHERE a.session = gates.session"
        f"  AND a.run = gates.run AND a.kind = '{GATE_ANSWER}'"
        "  AND a.detail LIKE '#' || gates.id || ' %'))"
        " WHERE answer IS NOT NULL"
    )


SCHEMA += GATES_CLOSED_EVENT + ";\n"
MIGRATIONS[29] = [GATES_CLOSED_EVENT, gates_closed_events]

# From version 31: the note an answer to the gate kept for the next step, stored by
# update_run in the transaction that closes the gate; the UI shows the files attached to it
# under the answer (lado.runs.gate_answer_attachments). NULL while the gate is open, for a
# gate closed with no note (a cancel), and for every gate closed before: their answers
# carried no files.
GATES_ANSWER_NOTE = "ALTER TABLE gates ADD COLUMN answer_note INTEGER REFERENCES notes(id)"
SCHEMA += GATES_ANSWER_NOTE + ";\n"
MIGRATIONS[30] = [GATES_ANSWER_NOTE]

# From version 32: the human's projects (lado.projects). A project's folder is stored
# nowhere: it is <workspace>/projects/<id>, derived each time.
PROJECTS_TABLE = """
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,  -- never changes: the folder's name
    title TEXT,           -- none: the id is shown
    created_at TEXT NOT NULL DEFAULT (datetime('now'))  -- UTC
)"""
SCHEMA += PROJECTS_TABLE + ";\n"
MIGRATIONS[31] = [PROJECTS_TABLE]

# From version 33: the project a session is in (lado.projects), set when the session is
# made and never changed; NULL for a session in no project and for every session made
# before. A project with sessions keeps its record: lado.projects.delete forgets them first.
SESSIONS_PROJECT = "ALTER TABLE sessions ADD COLUMN project TEXT REFERENCES projects(id)"
SCHEMA += SESSIONS_PROJECT + ";\n"
MIGRATIONS[32] = [SESSIONS_PROJECT]

# From version 34: a project's plain variables (lado.projects.set_variable), given to the
# agents of its sessions (lado.agent_env.resolve); they go with their project.
PROJECT_VARIABLES_TABLE = """
CREATE TABLE IF NOT EXISTS project_variables (
    project TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    value TEXT NOT NULL,
    PRIMARY KEY (project, name)
)"""
SCHEMA += PROJECT_VARIABLES_TABLE + ";\n"
MIGRATIONS[33] = [PROJECT_VARIABLES_TABLE]

# From version 35: when the agent's window opened (window_opened), NULL while its spawn has
# not made it; the session loop's window check waits for it (lado.runtime.check_windows).
# The agents of an older LADO run already: their windows count as opened.
AGENTS_WINDOW_AT = "ALTER TABLE agents ADD COLUMN window_at TEXT"
AGENTS_WINDOWS_OPENED = "UPDATE agents SET window_at = created_at"
SCHEMA += AGENTS_WINDOW_AT + ";\n"
MIGRATIONS[34] = [AGENTS_WINDOW_AT, AGENTS_WINDOWS_OPENED]

# From version 36: the model and the effort the agent runs on, each a name (NULL while
# unknown) with its source (MODEL_SOURCES) and a detail of the source (`profile work`). The
# agents of an older LADO, like a new one, run on their CLI's default.
AGENTS_MODEL = [
    "ALTER TABLE agents ADD COLUMN model TEXT",
    "ALTER TABLE agents ADD COLUMN model_source TEXT NOT NULL DEFAULT 'cli'",
    "ALTER TABLE agents ADD COLUMN model_detail TEXT",
    "ALTER TABLE agents ADD COLUMN effort TEXT",
    "ALTER TABLE agents ADD COLUMN effort_source TEXT NOT NULL DEFAULT 'cli'",
    "ALTER TABLE agents ADD COLUMN effort_detail TEXT",
]
SCHEMA += "".join(f"{step};\n" for step in AGENTS_MODEL)
MIGRATIONS[35] = AGENTS_MODEL

# From version 37: the session's power table (PowerTable, JSON; NULL for none), the model
# chosen for it. The sessions of an older LADO, like a new one without a model, have none.
SESSIONS_POWER = "ALTER TABLE sessions ADD COLUMN power TEXT"
SCHEMA += SESSIONS_POWER + ";\n"
MIGRATIONS[36] = [SESSIONS_POWER]

# From version 38: the human's model servers and configured models, each under a name
# taken ignoring case (`folded`, the name's casefold: SQLite's NOCASE folds ASCII only).
# A server's key is no column: it is the file `<LADO_HOME>/model-servers/<id>/key`
# (lado.model_settings), there exactly when the server has one. A server's models are not
# kept: they change on the server. A model refers to its server by id, which never changes.
MODEL_SERVERS_TABLE = """
CREATE TABLE IF NOT EXISTS model_servers (
    id TEXT PRIMARY KEY,          -- never changes: the key file's folder
    name TEXT NOT NULL,           -- as the human gave it
    folded TEXT NOT NULL UNIQUE,  -- name.casefold()
    address TEXT NOT NULL,        -- the probe's root (lado.model_servers.address)
    kind TEXT NOT NULL,           -- the probe's type
    apis TEXT NOT NULL,           -- JSON list of the APIs it proved
    created_at TEXT NOT NULL DEFAULT (datetime('now'))  -- UTC
)"""
MODELS_TABLE_38 = """
CREATE TABLE IF NOT EXISTS models (
    folded TEXT PRIMARY KEY,  -- name.casefold()
    name TEXT NOT NULL,
    cli TEXT NOT NULL,        -- a provider's name
    model TEXT NOT NULL,      -- as the CLI names it
    server TEXT REFERENCES model_servers(id),  -- NULL: the CLI's own way to its models
    created_at TEXT NOT NULL DEFAULT (datetime('now'))  -- UTC
)"""
SCHEMA += MODEL_SERVERS_TABLE + ";\n"
MIGRATIONS[37] = [MODEL_SERVERS_TABLE, MODELS_TABLE_38]

# From version 39: a configured model always lives on a server and has an id that never
# changes, so a reference survives a rename; a CLI's own models are no entries, they are read
# from the CLI. An agent CLI's default model is a reference: external (a model's id) or
# built-in (the CLI's name for it). No ON DELETE CASCADE: the core clears a default in the
# transaction that removes its model, and the foreign key refuses a stray delete.
MODELS_TABLE = """
CREATE TABLE IF NOT EXISTS models (
    id TEXT PRIMARY KEY,          -- never changes: references hold it
    folded TEXT NOT NULL UNIQUE,  -- name.casefold()
    name TEXT NOT NULL,
    cli TEXT NOT NULL,            -- a provider's name
    model TEXT NOT NULL,          -- as the CLI names it
    server TEXT NOT NULL REFERENCES model_servers(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now'))  -- UTC
)"""
CLI_DEFAULTS_TABLE = """
CREATE TABLE IF NOT EXISTS cli_defaults (
    cli TEXT PRIMARY KEY,                 -- a provider's name
    model_id TEXT REFERENCES models(id),  -- external
    builtin TEXT,                         -- built-in: the CLI's name for it
    CHECK ((model_id IS NULL) != (builtin IS NULL))
)"""
SCHEMA += MODELS_TABLE + ";\n" + CLI_DEFAULTS_TABLE + ";\n"
MODELS_BY_ID = [
    "ALTER TABLE models RENAME TO models_38",
    MODELS_TABLE,
    "INSERT INTO models (id, folded, name, cli, model, server, created_at)"
    " SELECT lower(hex(randomblob(6))), folded, name, cli, model, server, created_at"
    " FROM models_38 WHERE server IS NOT NULL",
    "DROP TABLE models_38",
    CLI_DEFAULTS_TABLE,
]
MIGRATIONS[38] = MODELS_BY_ID

# Whether LADO reminded the recipient once of the message's text it left unread
# (check_unread). The migration marks every message there reminded: one left unread under an
# older LADO is not reminded after the update.
MESSAGES_READ_REMINDED = "ALTER TABLE messages ADD COLUMN read_reminded INTEGER NOT NULL DEFAULT 0"
OLD_MESSAGES_READ_REMINDED = "UPDATE messages SET read_reminded = 1"
SCHEMA += MESSAGES_READ_REMINDED + ";\n"
MIGRATIONS[39] = [MESSAGES_READ_REMINDED, OLD_MESSAGES_READ_REMINDED]

# From version 41: the human's git servers (lado.git_servers), one per host and port. A
# server's token is no column: it is the file `<LADO_HOME>/git-servers/<id>/token`.
GIT_SERVERS_TABLE = """
CREATE TABLE IF NOT EXISTS git_servers (
    id TEXT PRIMARY KEY,          -- never changes: the token file's folder
    address TEXT NOT NULL,        -- the root (lado.git_servers.address)
    host TEXT NOT NULL UNIQUE,    -- host[:port], the server's identity
    kind TEXT NOT NULL,           -- a name of lado.git_kinds.KINDS
    login TEXT,                   -- NULL: saved with --kind, not checked
    added_at TEXT NOT NULL DEFAULT (datetime('now'))  -- UTC
)"""
SCHEMA += GIT_SERVERS_TABLE + ";\n"
MIGRATIONS[40] = [GIT_SERVERS_TABLE]

# From version 42: a git server's commit author (lado.git_servers.set_author), both or
# neither; agents commit to its repositories with it.
GIT_SERVERS_AUTHOR = [
    "ALTER TABLE git_servers ADD COLUMN author_name TEXT",
    "ALTER TABLE git_servers ADD COLUMN author_email TEXT",
]
SCHEMA += "".join(f"{step};\n" for step in GIT_SERVERS_AUTHOR)
MIGRATIONS[41] = GIT_SERVERS_AUTHOR

# Versions 43 and 44: the takeover of the GitHub login into the github.com git server, at
# most one row, apart from the server. Version 45 drops it (DROP_GITHUB_TAKEOVER): LADO no
# longer takes a GitHub login over.
GITHUB_TAKEOVER_TABLE = """
CREATE TABLE IF NOT EXISTS github_takeover (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    ran_at TEXT NOT NULL DEFAULT (datetime('now')),  -- UTC
    outcome TEXT NOT NULL,        -- saved, unchecked, refused, none, kept; pending: again
    source TEXT,                  -- e.g. "GH_TOKEN of your shell"; NULL for none found
    why TEXT                      -- a pending one's: why the GitHub CLI's login was not read
)"""
MIGRATIONS[42] = [GITHUB_TAKEOVER_TABLE]

# From version 44: LADO's own commit author (lado.commit_authors), at most one row, and a
# project's, both or neither; agents and LADO's first commits take them. lado.db alone holds
# them: nothing is written into a git config.
COMMIT_AUTHOR_TABLE = """
CREATE TABLE IF NOT EXISTS commit_author (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    name TEXT NOT NULL,
    email TEXT NOT NULL
)"""
PROJECTS_AUTHOR = [
    "ALTER TABLE projects ADD COLUMN author_name TEXT",
    "ALTER TABLE projects ADD COLUMN author_email TEXT",
]
SCHEMA += COMMIT_AUTHOR_TABLE + ";\n" + "".join(f"{step};\n" for step in PROJECTS_AUTHOR)
MIGRATIONS[43] = [COMMIT_AUTHOR_TABLE, *PROJECTS_AUTHOR]

# From version 45: no record of the GitHub login's takeover (GITHUB_TAKEOVER_TABLE).
DROP_GITHUB_TAKEOVER = "DROP TABLE IF EXISTS github_takeover"
MIGRATIONS[44] = [DROP_GITHUB_TAKEOVER]

# From version 46: the requests of an agent's launch the server must not apply twice, by
# the id its client gave them, with the answer the server gave (store_request). No foreign
# key to agents: a row outlives the agent's next launch and its forget; pruning ends it
# (prune_requests). A hook event is kind HOOK_REQUEST, state ANSWERED; a tool call the
# server makes kind TOOL_REQUEST, state STARTED (start_request) then ANSWERED.
AGENT_REQUESTS_TABLE = """
CREATE TABLE IF NOT EXISTS agent_requests (
    session TEXT NOT NULL,
    agent TEXT NOT NULL,
    instance TEXT NOT NULL,
    id TEXT NOT NULL,
    kind TEXT NOT NULL,  -- hook
    state TEXT NOT NULL,  -- answered
    answer TEXT,  -- the JSON body the server answered
    at REAL NOT NULL,  -- time.time() at its commit
    PRIMARY KEY (session, agent, instance, id, kind)
)"""
# And when the agent's latest turn began, by its turn-start hook's own time (set_turn_at):
# NULL before its first turn, as for the agents of an older LADO.
AGENTS_TURN_AT = "ALTER TABLE agents ADD COLUMN turn_at REAL"
SCHEMA += AGENT_REQUESTS_TABLE + ";\n" + AGENTS_TURN_AT + ";\n"
MIGRATIONS[45] = [AGENT_REQUESTS_TABLE, AGENTS_TURN_AT]
HOOK_REQUEST = "hook"  # agent_requests.kind of a hook event
TOOL_REQUEST = "tool"  # agent_requests.kind of a tool call the server makes
ANSWERED = "answered"  # agent_requests.state of a request answered
STARTED = "started"  # agent_requests.state of a tool call being made, never answered yet

# From version 47: the environment the session's server-side work needs, a JSON object of
# variable -> value written at each start and resume (add_session, resume_session): the tmux
# socket its windows run on (lado.tmux.VARIABLE). A key not in it was not recorded.
SESSIONS_ENVIRONMENT = "ALTER TABLE sessions ADD COLUMN environment TEXT NOT NULL DEFAULT '{}'"
SCHEMA += SESSIONS_ENVIRONMENT + ";\n"
MIGRATIONS[46] = [SESSIONS_ENVIRONMENT]

# Where an agent's model or effort came from. Each later way of choosing one adds a token;
# a token this LADO does not know (a newer LADO's row) is shown as itself (source_words).
CLI_DEFAULT = "cli"  # the CLI's own choice: its default or its own settings
CLI_CONFIG = "cli-config"  # the user's config of the CLI, carried by LADO into the agent
SESSION = "session"  # the session's model (PowerTable), chosen with lado start --model
DEFAULT_MODEL = "default"  # its CLI's default model of Settings → Agent CLIs (cli_defaults)
SUPERVISOR_CHOICE = "supervisor"  # named in spawn_worker(model=...)
CLI_CHANGED = "cli-changed"  # another model than the launch chose, named by the CLI
MODEL_SOURCES = {
    CLI_DEFAULT: "CLI default",
    CLI_CONFIG: "your {cli} config",
    SESSION: "chosen for the session",
    DEFAULT_MODEL: "default in Settings",
    SUPERVISOR_CHOICE: "chosen by the supervisor",
    CLI_CHANGED: "changed in the agent CLI",
}


def source_words(source: str, detail: str | None, cli_title: str) -> str:
    """What the human reads for a source of a model or effort: its words for the CLI titled
    `cli_title` (by its own name: "Codex CLI" says "your Codex config"), then the detail."""
    words = MODEL_SOURCES.get(source, source).format(cli=cli_title.removesuffix(" CLI"))
    return f"{words}, {detail}" if detail else words


# Note kinds. A report is a state's own: a work state's flow_advance, the answer at an
# approval or choice gate. An override is the human's past the flow (flow-set's reason, an
# answer at a loop limit): kept, but never taken for the state's report.
REPORT = "report"
OVERRIDE = "override"


@dataclass
class Agent:
    session: str
    name: str
    role: str
    cwd: str
    branch: str | None
    task: str | None
    status: str
    provider: str
    instance: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    run: str | None = None  # the flow run it works for
    seen_at: float = 0  # when its latest hook ran (time.time()); 0 for none yet
    waiting_for: str | None = None  # the request it waits for, while waiting (`wait`)
    resume_at: float | None = None  # when LADO tells it to go on (`schedule_resume`)
    resumes: int = 0  # how many times it was told so since its last other turn's end
    read_only: bool = False  # its role changes nothing in the repository (lado.kits)
    created_at: str = ""  # UTC, "YYYY-MM-DD HH:MM:SS", when it was added; set by the database
    window_at: str | None = None  # UTC, when its window opened (window_opened); None before
    # What it runs on (AGENTS_MODEL): a name, None while unknown, with its source and detail.
    model: str | None = None
    model_source: str = CLI_DEFAULT
    model_detail: str | None = None
    effort: str | None = None
    effort_source: str = CLI_DEFAULT
    effort_detail: str | None = None
    # When its latest turn began, by its turn-start hook's own time (set_turn_at); None
    # before its first turn since schema 46.
    turn_at: float | None = None


@dataclass(frozen=True)
class Choice:
    """A model or an effort chosen for an agent at its launch, with where it came from."""

    name: str | None  # None: no name chosen, only a source and its detail
    source: str  # one of MODEL_SOURCES
    detail: str | None = None


# A power table's levels; an agent takes DEFAULT_LEVEL's row.
LEVELS = ("light", "normal", "heavy")
DEFAULT_LEVEL = "normal"


@dataclass(frozen=True)
class PowerRow:
    """A model of a session, in one of three forms: built-in (`model` as the CLI names it),
    external (`model_id`, a configured model's id, with `model` and `name` as copies for the
    words after its removal; a launch reads the entry by id), or the CLI's own settings
    (`model` "", past any default)."""

    cli: str  # a provider's name
    model: str
    model_id: str | None = None
    name: str | None = None

    @property
    def shown(self) -> str:
        """The row's model for the human."""
        return self.name or self.model


@dataclass(frozen=True)
class PowerTable:
    """What a session's agents run on, by level: a CLI and a model for each of LEVELS.
    Kept as one JSON document ({"normal": {"cli": ..., "model": ...}, ...}). `readable` is
    False for a stored text that is no such table (unreadable): it has no rows, so nothing
    calls `row` on it unchecked; its session lists as any, and refuses a resume that keeps it
    (lado.model_settings.start_model)."""

    rows: dict[str, PowerRow]
    readable: bool = True

    @classmethod
    def of(cls, row: PowerRow) -> "PowerTable":
        """The table of one model: every level the same."""
        return cls({level: row for level in LEVELS})

    @classmethod
    def single(cls, cli: str, model: str) -> "PowerTable":
        """The table of one built-in model."""
        return cls.of(PowerRow(cli, model))

    @classmethod
    def unreadable(cls) -> "PowerTable":
        return cls({}, readable=False)

    def row(self, level: str = DEFAULT_LEVEL) -> PowerRow:
        return self.rows[level]

    def to_json(self) -> str:
        return json.dumps(
            {
                level: {key: value for key, value in asdict(row).items() if value is not None}
                for level, row in self.rows.items()
            }
        )

    @classmethod
    def from_json(cls, text: str) -> "PowerTable":
        """The table `text` holds, keys it does not know ignored; never raises: anything else
        is `unreadable`."""
        try:
            found = json.loads(text)
        except ValueError:
            return cls.unreadable()
        if not isinstance(found, dict) or DEFAULT_LEVEL not in found:
            return cls.unreadable()
        rows = {level: _power_row(row) for level, row in found.items()}
        if None in rows.values():
            return cls.unreadable()
        return cls(rows)


def _power_row(row: object) -> PowerRow | None:
    """The row a stored `row` holds, None for what is no row."""
    if not isinstance(row, dict):
        return None
    cli, model = row.get("cli"), row.get("model")
    model_id, name = row.get("model_id"), row.get("name")
    if not (isinstance(cli, str) and isinstance(model, str)):
        return None
    if not all(value is None or isinstance(value, str) for value in (model_id, name)):
        return None
    return PowerRow(cli, model, model_id, name)


@dataclass
class Session:
    name: str
    repo: str
    permission_mode: str | None
    provider: str
    kits: list[str] = field(default_factory=lambda: ["default"])
    without: list[str] = field(default_factory=list)  # switched-off agents, skills, MCP
    stopped_at: str | None = None  # UTC; None while it runs
    # UTC, "YYYY-MM-DD HH:MM:SS.SSS", when it was added (add_session); older rows have
    # whole seconds
    created_at: str = ""
    title: str | None = None  # the human's label over the name; None for none
    resume_at_start: bool = False  # stopped by its container's stop, to resume at its start
    project: str | None = None  # the project's id (lado.projects); never changes
    power: PowerTable | None = None  # the model chosen for it; None: its CLI's default
    # What its server-side work needs of the environment it was started in (SESSIONS_ENVIRONMENT).
    environment: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Marketplace:
    name: str
    url: str | None  # None for the official one
    enabled: bool
    updated_at: str | None  # UTC; None while its clone was never brought up to date


@dataclass(frozen=True)
class InstalledKit:
    """A kit the user installed: from git (address, tag, commit) or a folder."""

    name: str
    address: str | None = None
    tag: str | None = None  # the version tag vX.Y.Z
    commit: str | None = None  # the commit of the tag when it was installed
    folder: str | None = None
    marketplace: str | None = None  # the marketplace it was added from, if any
    installed_at: str | None = None  # UTC; set by add_kit
    updated_at: str | None = None  # UTC; None while never updated


@dataclass
class Message:
    id: int
    sender: str
    summary: str
    body: str = ""
    recipient: str = ""
    state: str = ""
    created_at: str = ""  # UTC, "YYYY-MM-DD HH:MM:SS.SSS"; older rows have whole seconds
    attempts: int = 0  # how often it was typed into the recipient's window
    sent_at: float | None = None  # when it was last typed or handed over (time.time())
    kind: str = "message"  # MESSAGE | QUESTION
    # A question's (ask_human): its choices (None for none), whether the human may answer in
    # their own words, its state and the id of its answer; of a QUESTION_STOPPED one, the
    # id of LADO's message that told the supervisor of it (tell_questions).
    choices: list[str] | None = None
    free_answer: bool = False
    question_state: str | None = None
    answered_by: int | None = None
    reply_to: int | None = None  # an answer's or dismissal's: the question's id
    choice: str | None = None  # an answer's: the choice taken, if one was
    reply_state: str | None = None  # the human's message to an agent: REPLIED | MISSING
    channel: str | None = None  # how it was handed over: TYPED | HOOK_OUTPUT | TOOL_RESULT
    printed_at: float | None = None  # when its turn-end hook printed it (MESSAGES_PRINTED)
    attachments: int = 0  # how many artifacts it carries (message_attachments)
    # A question's: the lead's recommendation on it (RECOMMENDATION).
    recommendation_state: str | None = None
    recommendation: str = ""
    recommended_choice: str | None = None
    recommendation_disagrees: bool = False
    recommended_at: str | None = None
    recommendation_request: int | None = None

    @property
    def title(self) -> str:
        """The summary; for a message from before summaries, the first line of its body."""
        if self.summary:
            return self.summary
        first = self.body.strip().split("\n", 1)[0].rstrip()
        return first if len(first) <= SUMMARY_LIMIT else first[: SUMMARY_LIMIT - 1] + "…"

    @property
    def to_read(self) -> bool:
        """Whether it has more than its line, for read_messages: TO_READ of a loaded one."""
        return bool(self.body or self.attachments)


@dataclass
class Event:
    id: int
    agent: str
    kind: str
    detail: str
    created_at: str  # UTC, "YYYY-MM-DD HH:MM:SS.SSS"
    run: str | None = None


@dataclass
class Run:
    """A flow run: one task going through the states of a flow (lado.runs)."""

    session: str
    name: str  # <flow>/<slug>
    flow: str
    # The flow as it was at the start, JSON as stored: read by runs.flow_of, so a run whose
    # snapshot cannot be read still reads.
    snapshot: str
    kit: dict  # name, version, source of the flow's kit
    task: str
    state: str
    worktree: str
    branch: str
    visits: dict[str, int] = field(default_factory=dict)
    status: str = ACTIVE
    reason: str = ""  # why it waits for the human, or was cancelled
    note: str = ""  # the previous step's note, one line
    note_body: str = ""
    language: str = ""  # the human's language, for the notes; "" for none given
    created_at: str = ""


@dataclass
class Gate:
    """A question to the human from a waiting run; open while `answer` is None."""

    session: str
    run: str
    state: str  # the gate state, or the state a loop limit kept the run out of
    kind: str  # approval | choice | loop
    question: str
    options: list[str]
    note: str = ""  # the note of the step that led here
    note_body: str = ""
    id: int = 0
    answer: str | None = None  # an option, or how it was closed otherwise
    comment: str = ""
    answered_by: str = ""
    created_at: str = ""
    answered_at: str | None = None
    note_id: int | None = None  # the note that led here (GATES_NOTE); None for none kept
    attachments: int = 0  # how many artifacts that note carries
    closed_event: int | None = None  # the event its closing wrote (GATES_CLOSED_EVENT)
    answer_note: int | None = None  # the note its answer kept (GATES_ANSWER_NOTE)
    # The lead's recommendation on it (RECOMMENDATION).
    recommendation_state: str | None = None
    recommendation: str = ""
    recommended_choice: str | None = None
    recommendation_disagrees: bool = False
    recommended_at: str | None = None
    recommendation_request: int | None = None


@dataclass(frozen=True)
class Note:
    """A note a run's step reported, kept with the state it was reported from."""

    state: str
    summary: str
    body: str
    created_at: str
    id: int = 0
    run: str = ""
    kind: str = REPORT
    actor: str = ""  # who reported it; '' before version 15
    outcome: str = ""  # '' before version 15 and for the human's flow-set
    target: str = ""  # where the outcome leads (NOTES_STEP); '' before version 15
    attachments: int = 0  # how many artifacts it carries (note_attachments)


@dataclass(frozen=True)
class Noted:
    """How update_run keeps the new note: the state it was reported from, its kind (REPORT
    or OVERRIDE), and the step: who reported it, the outcome and where it leads."""

    state: str
    kind: str
    actor: str = ""
    outcome: str = ""
    target: str = ""


NOTE_COLUMNS = (
    "state, summary, body, created_at, id, run, kind, actor, outcome, target,"
    " (SELECT count(*) FROM attachments WHERE note = notes.id) AS attachments"
)
# A gate's columns, with how many artifacts the note that led to it carries.
GATE_COLUMNS = "*, (SELECT count(*) FROM attachments WHERE note = gates.note_id) AS attachments"


# Who closes a run's open gate, the answer, a comment, and the id of the gate that must be
# the open one (an answer), or None to close whichever is open, if any (an override).
Close = tuple[str, str, str, int | None]
# Artifacts attached to a message or a note: (artifact id, record id) each, in order, as the
# store gives them (lado.artifacts.resolve_attachments).
Attached = list[tuple[str, str]] | tuple[()]


_not_made_in_process = False  # set by home_not_made
# Set by home_not_made(here=True) for the current context (a thread starts without it).
_not_made_here: ContextVar[bool] = ContextVar("lado_home_not_made", default=False)


@contextmanager
def home_not_made(here: bool = False) -> Iterator[None]:
    """Within it, this process makes neither LADO_HOME (home() gives it as it is) nor
    lado.db (a connection opens only one that is there; one gone is a
    sqlite3.OperationalError), so a home deleted under it stays deleted. The session
    loop's (lado.loop.run). `here`: only the current context does not, so the server's
    thread of a session (lado.server.run.Keeper) leaves the server's other threads as
    they are."""
    global _not_made_in_process
    if here:
        token = _not_made_here.set(True)
        try:
            yield
        finally:
            _not_made_here.reset(token)
        return
    before, _not_made_in_process = _not_made_in_process, True
    try:
        yield
    finally:
        _not_made_in_process = before


def _not_made() -> bool:
    return _not_made_in_process or _not_made_here.get()


def home() -> Path:
    """LADO_HOME, made when it is not there (not within home_not_made): closed to other
    users (700), whatever the umask; its parents as the umask makes them."""
    return home_path() if _not_made() else lado_home.made()


def close_home() -> None:
    """Close LADO_HOME to other users (700) when the user owns it and its group or others
    have any permission, silently; another owner's folder stays as it is (`lado doctor`
    names it). `lado start` and `lado server` call it first. A chmod that fails is
    journaled, never raised."""
    path = home()
    try:
        st = path.stat()
        if st.st_uid == os.getuid() and st.st_mode & 0o077:
            path.chmod(0o700)
    except OSError as exc:
        from lado import telemetry

        telemetry.record("home:close", exc)


def open_lock(path: Path, mode: str = "a") -> IO:
    """A lock file of LADO's in LADO_HOME, opened for appending (`a+` reads too): made 600
    whatever the umask; one that is there keeps its mode."""
    return os.fdopen(os.open(path, os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o600), mode)


def home_path() -> Path:
    """LADO_HOME, not made when it is not there (`lado uninstall`)."""
    return lado_home.path()


class SchemaError(RuntimeError):
    """lado.db has another schema than this LADO's: older (migrate() upgrades it), newer or
    incompatible. connect() raises it and changes nothing."""


WAL_RETRY = 10  # seconds _to_wal tries again to switch a "locked" new lado.db to WAL


def _open() -> sqlite3.Connection:
    """A connection to lado.db as it is: it never switches the database to WAL, which only
    a holder of `_making` does (`_to_wal`). A sqlite3.Error on the way is raised as it is,
    with the notes of `_noted` (the step that failed)."""
    path = home_path() / "lado.db"
    step, conn = "opening it", None
    try:
        if _not_made():
            uri = f"{path.absolute().as_uri()}?mode=rw"
            conn = sqlite3.connect(uri, uri=True, timeout=BUSY_TIMEOUT, isolation_level=None)
        else:
            path = home() / "lado.db"
            # SQLite makes a database with the umask's mode and gives its -wal and -shm the
            # database's: a new one is made empty (a valid database) and 600 first.
            with suppress(FileExistsError):
                os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
            conn = sqlite3.connect(path, timeout=BUSY_TIMEOUT, isolation_level=None)
        conn.row_factory = sqlite3.Row
        step = "turning its foreign keys on"
        conn.execute("PRAGMA foreign_keys = ON")
        # In WAL a commit then holds the write lock without an fsync (a busy disk stretched
        # it to seconds); a power cut may lose the last commits, never the database.
        step = "setting its synchronous mode"
        conn.execute("PRAGMA synchronous = NORMAL")
    except sqlite3.Error as exc:
        if conn is not None:
            conn.close()
        _noted(exc, step, path)
        raise
    return conn


def _to_wal(conn: sqlite3.Connection) -> None:
    """Switch lado.db, open in `conn`, to WAL mode, which stays in the file: only inside
    `_making`, as two processes switching a new database at once fail (one deletes the
    rollback journal the other just deleted: SQLITE_IOERR_DELETE_NOENT, LAD-423). A
    sqlite3.Error is raised with the notes of `_noted`, the time a lock was retried too."""
    # The switch takes no busy wait: a process reading the new lado.db at the same moment
    # (a fast path of `_opened`) makes it "locked" at once. Tried again within WAL_RETRY.
    deadline, locked_at = time.monotonic() + WAL_RETRY, None
    while True:
        try:
            conn.execute("PRAGMA journal_mode = WAL")
            return
        except sqlite3.Error as exc:
            if locked_at is None and "locked" in str(exc):
                locked_at = time.monotonic()
            if "locked" not in str(exc) or time.monotonic() >= deadline:
                retried = None if locked_at is None else time.monotonic() - locked_at
                _noted(exc, "switching it to WAL", home_path() / "lado.db", retried)
                raise
            time.sleep(0.05)


@contextmanager
def _noting(step: str) -> Iterator[None]:
    """A sqlite3.Error in the block gets the notes of `_noted` and goes on."""
    try:
        yield
    except sqlite3.Error as exc:
        _noted(exc, step, home_path() / "lado.db")
        raise


def _noted(exc: sqlite3.Error, step: str, path: Path, retried: float | None = None) -> None:
    """Add notes (PEP 678) to a failure to open or make lado.db, its type and message
    unchanged (callers and loop.is_locked tell a lock by them): SQLite's extended code
    (Python 3.11+), the step and for a lock the time it was retried, the database's files
    and the processes that have them open. Run only on a failure; never raises: a part
    that fails says `unknown`."""
    name, code = getattr(exc, "sqlite_errorname", None), getattr(exc, "sqlite_errorcode", None)
    if name is None:
        python = f"{sys.version_info.major}.{sys.version_info.minor}"
        first = f"SQLite's extended code is not given by Python {python}"
    else:
        first = f"SQLite {name} ({code})"
    again = "" if retried is None else f", retried for {retried:.1f} s"
    files = [path.with_name(path.name + suffix) for suffix in ("", "-wal", "-shm")]
    sizes = []
    for file in files:
        try:
            sizes.append(f"{file.name} {file.stat().st_size} bytes")
        except FileNotFoundError:
            sizes.append(f"{file.name} missing")
        except OSError as error:
            sizes.append(f"{file.name} {error.strerror}")
    try:
        holders = _holders(files)
        if holders is None:
            held = "which processes have it open is not known here"
        elif not holders:
            held = "open in no other process"
        else:
            me = os.getpid()
            shown = [
                f"pid {pid}{' (this process)' if pid == me else ''} {_shown(command)}".rstrip()
                for pid, command in holders[:8]
            ]
            more = f"; {len(holders) - 8} more" if len(holders) > 8 else ""
            held = "open in " + "; ".join(shown) + more
    except Exception as error:
        held = f"open in unknown processes ({type(error).__name__}: {error})"
    for line in (first, f"failed {step}{again} ({path})", "files " + ", ".join(sizes), held):
        if hasattr(exc, "add_note"):
            exc.add_note(f"lado.db: {line}")
        else:  # Python 3.10: the same list, which nothing prints there
            exc.__notes__ = [*getattr(exc, "__notes__", []), f"lado.db: {line}"]


def _shown(command: str) -> str:
    """A holder's command line as `_noted` shows it: each word that is an absolute path by
    its last part (a venv's python is `python`), cut at 160 characters with `…`."""
    words = [Path(word).name or word if word.startswith("/") else word for word in command.split()]
    line = " ".join(words)
    return line if len(line) <= 160 else line[:159] + "…"


def _holders(paths: Sequence[Path]) -> list[tuple[int, str]] | None:
    """The processes that have one of `paths` open, each its pid and command line; None
    where the system does not tell (not Linux or macOS, lsof missing or failing). Linux
    reads /proc (processes of other users are skipped), macOS asks lsof and ps."""
    if sys.platform.startswith("linux"):
        wanted = {str(p) for p in paths} | {str(p.resolve()) for p in paths}
        found = []
        for proc in Path("/proc").iterdir():
            if not proc.name.isdigit():
                continue
            try:
                fds = list((proc / "fd").iterdir())
            except OSError:
                continue
            targets = set()
            for fd in fds:  # one may close meanwhile (this listing's own)
                with suppress(OSError):
                    targets.add(os.readlink(fd))
            if targets & wanted:
                command = b""
                with suppress(OSError):
                    command = (proc / "cmdline").read_bytes().replace(b"\0", b" ").strip()
                found.append((int(proc.name), command.decode(errors="replace")))
        return sorted(found)
    if sys.platform == "darwin":
        import subprocess

        there = [str(p) for p in paths if p.exists()]
        if not there:
            return []
        try:
            listed = subprocess.run(
                ["lsof", "-t", "--", *there], capture_output=True, text=True, timeout=5
            )
            pids = sorted({int(word) for word in listed.stdout.split()})
            if not pids:  # lsof lists none with no complaint, or it failed
                return None if listed.stderr.strip() else []
            shown = subprocess.run(
                ["ps", "-o", "pid=,command=", "-p", ",".join(map(str, pids))],
                capture_output=True,
                text=True,
                timeout=5,
            )
        except (OSError, subprocess.SubprocessError, ValueError):
            return None
        commands = dict.fromkeys(pids, "")
        for line in shown.stdout.splitlines():
            pid, _, command = line.strip().partition(" ")
            if pid.isdigit():
                commands[int(pid)] = command.strip()
        return sorted(commands.items())
    return None


OLDER, NEWER, INCOMPATIBLE = "older", "newer", "incompatible"  # schema_refusal's kinds


def schema_refusal(conn: sqlite3.Connection) -> tuple[str, str] | None:
    """Why this LADO refuses the lado.db open in `conn`: OLDER, NEWER or INCOMPATIBLE and
    the refusal's text, which connect() raises and `lado doctor` shows. None at this
    LADO's schema, or for an empty database (connect() makes its tables). Reads only."""
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version == SCHEMA_VERSION:
        return None
    where = home_path() / "lado.db"
    if version in MIGRATIONS:
        return OLDER, (
            f"{where} has schema version {version} and this LADO knows "
            f"{SCHEMA_VERSION}: LADO was upgraded under a running session. Run "
            "`lado stop --all`, then `lado start`; with no session running, any `lado` "
            "command upgrades the database"
        )
    if version > SCHEMA_VERSION:
        return NEWER, (
            f"{where} has schema version {version}, made by a newer LADO "
            f"(this one knows up to {SCHEMA_VERSION}); upgrade LADO, and restart a "
            "session that runs on this version with `lado stop` and `lado start`"
        )
    tables = conn.execute("SELECT count(*) FROM sqlite_master WHERE type = 'table'").fetchone()
    if version or tables[0]:
        return INCOMPATIBLE, (
            f"{where} has an incompatible schema (version {version}); "
            "stop all LADO sessions and delete it"
        )
    return None


def read_schema_refusal() -> tuple[str, str] | None:
    """schema_refusal of lado.db, None when there is none. Reads only: unlike connect(), it
    never makes the database or LADO_HOME."""
    path = home_path() / "lado.db"
    if not path.exists():
        return None
    with closing(
        sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=BUSY_TIMEOUT)
    ) as conn:
        return schema_refusal(conn)


@contextmanager
def _making() -> Iterator[None]:
    """One process at a time opens a lado.db that is not at this LADO's schema, and makes
    it when there is none: an exclusive flock on LADO_HOME itself (no file of its own),
    released when the folder's descriptor closes. None while LADO_HOME is not there and
    must not be made (home_not_made: no lado.db to make either)."""
    import fcntl

    if _not_made() and not home_path().is_dir():
        yield
        return
    fd = os.open(home(), os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    """lado.db, made when there is none. It never migrates: another schema version is a
    SchemaError, so no process opening it upgrades the database under a running session
    (only migrate() does, which the CLI calls when no session runs). One process makes it at
    a time (`_making`): another that opens it meanwhile waits and finds it whole. Inside
    `transaction()` it is that transaction's connection, the caller's own transaction a
    savepoint of it (`_Nested`); inside `kept_connection()` the one it keeps."""
    if (ambient := getattr(_ambient, "conn", None)) is not None:
        _ambient.depth += 1
        nested = _Nested(ambient, _ambient.depth)
        try:
            yield nested
        finally:
            _ambient.depth -= 1
            nested.close()
        return
    kept: _Kept | None = getattr(_kept, "box", None)
    conn = kept.take() if kept is not None else None
    if conn is None:
        # Taken before the open: a file replaced in between differs at the next take.
        file = _db_file() if kept is not None else None
        conn = _opened()
        if kept is not None:
            kept.conn, kept.file = conn, file
    try:
        yield conn
    finally:
        if kept is None:
            conn.close()
        else:
            kept.release()


def _opened() -> sqlite3.Connection:
    """A new connection to lado.db at this LADO's schema, made when there is none (connect).
    Without a lock it takes only a made database, one in WAL at this schema; any other goes
    on under `_making`, the only place that switches it to WAL and makes its tables. A
    sqlite3.Error of the open or the making carries the notes of `_noted`; the connection
    is closed then."""
    conn = _open() if _not_made() or (home_path() / "lado.db").exists() else None
    try:
        if conn is not None:
            with _noting("reading its journal mode"):
                made = conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
            with _noting("reading its schema version"):
                version = conn.execute("PRAGMA user_version").fetchone()[0]
            if made and version == SCHEMA_VERSION:
                return conn
            conn.close()
        with _making():
            conn = _open()
            _to_wal(conn)
            with _noting("reading its schema version"):
                version = conn.execute("PRAGMA user_version").fetchone()[0]
                refused = None if version == SCHEMA_VERSION else schema_refusal(conn)
            if refused is not None:
                raise SchemaError(refused[1])
            if version != SCHEMA_VERSION:
                with _noting("making its tables"):
                    conn.executescript(SCHEMA)
                    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        return conn
    except BaseException:
        if conn is not None:
            conn.close()
        raise


def _db_file() -> tuple[str, int, int] | None:
    """Which file lado.db is now: its path and its inode, None when there is none."""
    path = home_path() / "lado.db"
    try:
        st = os.stat(path)
    except OSError:
        return None
    return str(path), st.st_dev, st.st_ino


class _Kept:
    """The connection `kept_connection` keeps for its thread, and the lado.db file it was
    opened on (`_db_file`)."""

    def __init__(self) -> None:
        self.conn: sqlite3.Connection | None = None
        self.file: tuple[str, int, int] | None = None

    def take(self) -> sqlite3.Connection | None:
        """The kept connection while lado.db is the file it was opened on and of this
        LADO's schema; else None, the connection closed, so that connect() opens anew: a
        new file, an error for a gone one (home_not_made), a SchemaError for another
        schema. SQLite re-reads a schema another connection changed by itself."""
        if self.conn is None:
            return None
        try:
            if (
                _db_file() == self.file
                and self.conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            ):
                return self.conn
        except sqlite3.Error:
            pass
        self.drop()
        return None

    def release(self) -> None:
        """Between two calls the connection holds no transaction (one left open is rolled
        back, as closing it did); one that cannot is closed."""
        if self.conn is not None and self.conn.in_transaction:
            try:
                self.conn.execute("ROLLBACK")
            except sqlite3.Error:
                self.drop()

    def drop(self) -> None:
        if self.conn is not None:
            self.conn.close()
        self.conn, self.file = None, None


# The thread's kept connection (`kept_connection`): its _Kept while a block runs.
_kept = threading.local()


@contextmanager
def kept_connection() -> Iterator[None]:
    """Within it, connect() in this thread outside a transaction() gives one connection,
    opened at its first use and closed when the block ends, instead of a new one per call:
    opening lado.db parses its whole schema, which cost a session's passes (lado.loop.passes,
    every 2 s) nearly all their CPU. Every call still checks the schema, sees what other
    processes wrote and leaves no transaction behind (`_Kept`); every `state` function reads
    its rows whole, so no read snapshot is left between calls either. A lado.db deleted or
    replaced meanwhile is never written through: the next call opens anew. Another thread's
    calls have their own connections. Nested, the outer block keeps it."""
    if getattr(_kept, "box", None) is not None:
        yield
        return
    _kept.box = box = _Kept()
    try:
        yield
    finally:
        _kept.box = None
        box.drop()


# The thread's transaction (`transaction`): its connection, how deep `connect` is nested in
# it, and what runs after its commit (`after_commit`).
_ambient = threading.local()


class _Nested:
    """The transaction's connection as `connect` gives it inside `transaction`: a caller's
    own `BEGIN IMMEDIATE ... COMMIT` or `ROLLBACK` is a savepoint of the transaction, and a
    savepoint left open when it closes is undone, as closing a connection undoes its
    transaction."""

    def __init__(self, conn: sqlite3.Connection, depth: int):
        self._conn, self._name, self._open = conn, f"sp{depth}", False

    def execute(self, sql: str, *args) -> sqlite3.Cursor:
        word = sql.strip().upper()
        if word == "BEGIN IMMEDIATE":
            self._open = True
            return self._conn.execute(f"SAVEPOINT {self._name}")
        if word == "COMMIT" and self._open:
            self._open = False
            return self._conn.execute(f"RELEASE {self._name}")
        if word == "ROLLBACK" and self._open:
            self._open = False
            self._conn.execute(f"ROLLBACK TO {self._name}")
            return self._conn.execute(f"RELEASE {self._name}")
        return self._conn.execute(sql, *args)

    def executemany(self, sql: str, rows) -> sqlite3.Cursor:
        return self._conn.executemany(sql, rows)

    def close(self) -> None:
        if self._open:
            self.execute("ROLLBACK")


@contextmanager
def transaction() -> Iterator[None]:
    """One transaction for every `state` call of this thread in the block (a hook event's,
    lado.agent_api): it commits when the block ends and rolls back when it raises, a
    BaseException too. It takes the write lock at its start, so nothing slow may run in it:
    every other process waits for lado.db meanwhile. What `after_commit` queued in it runs
    after the commit, in order; nothing of it after a rollback. Another thread's calls have
    their own connections. Not nested: nothing needs it."""
    if getattr(_ambient, "conn", None) is not None:
        raise RuntimeError("a transaction is open in this thread already")
    committed = False
    with connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        _ambient.conn, _ambient.depth, _ambient.after = conn, 0, []
        try:
            yield
            conn.execute("COMMIT")
            committed = True
        finally:
            after, _ambient.conn, _ambient.after = _ambient.after, None, None
            if not committed:
                with suppress(sqlite3.Error):  # closing the connection rolls back too
                    conn.execute("ROLLBACK")
    for run in after:
        try:
            run()
        except Exception as error:  # the commit holds; the effect's failure is journaled
            from lado import telemetry

            telemetry.record("state:after-commit", error)


def after_commit(run: Callable[[], None]) -> None:
    """Run `run` once this thread's transaction commits, never if it rolls back; at once
    outside one. For an effect outside lado.db (typing into tmux, an agent's files), which a
    rollback could not undo."""
    queued = getattr(_ambient, "after", None)
    if queued is None:
        run()
    else:
        queued.append(run)


def schema_version() -> int | None:
    """lado.db's schema version, None when there is no lado.db. Reads only: unlike
    connect(), it never makes the database, LADO_HOME or refuses a schema."""
    path = home_path() / "lado.db"
    if not path.exists():
        return None
    conn = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=BUSY_TIMEOUT)
    try:
        return conn.execute("PRAGMA user_version").fetchone()[0]
    finally:
        conn.close()


def pending_migration() -> tuple[int, list[str]] | None:
    """When migrate() would upgrade lado.db: its schema version and the sessions it does
    not mark stopped. Reads only: changes nothing in the database (a WAL database opened
    read-only may leave lado.db-wal and lado.db-shm behind)."""
    path = home() / "lado.db"
    if not path.exists():
        return None
    conn = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=BUSY_TIMEOUT)
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version not in MIGRATIONS:
            return None
        columns = {row[1] for row in conn.execute("PRAGMA table_info(sessions)")}
        # Before version 8 a session could not be stopped.
        where = " WHERE stopped_at IS NULL" if "stopped_at" in columns else ""
        rows = conn.execute(f"SELECT name FROM sessions{where} ORDER BY name").fetchall()
    finally:
        conn.close()
    return version, [row[0] for row in rows]


def recorded_sockets() -> dict[str, str]:
    """The tmux socket each session recorded at its start (Session.environment), read only
    and on any schema that has the record, so also before a pending migration; none before
    the record (SESSIONS_ENVIRONMENT)."""
    path = home() / "lado.db"
    if not path.exists():
        return {}
    conn = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=BUSY_TIMEOUT)
    try:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(sessions)")}
        if "environment" not in columns:
            return {}
        rows = conn.execute("SELECT name, environment FROM sessions").fetchall()
    finally:
        conn.close()
    sockets = {}
    for name, environment in rows:
        socket = json.loads(environment).get("LADO_TMUX_SOCKET")  # lado.tmux.VARIABLE
        if socket:
            sockets[name] = socket
    return sockets


def backups() -> Path:
    """Where a migration's copy of lado.db goes, the only copy LADO makes (`lado update` of
    0.42 and older left its own there too)."""
    return home() / "backups"


def copy_db(source: Path, target: Path) -> None:
    """`source` into `target` by SQLite's backup API, never a file copy: lado.db runs in WAL
    mode, and its -wal file would outlive a copy."""
    with closing(sqlite3.connect(source, timeout=BUSY_TIMEOUT)) as src:
        with closing(sqlite3.connect(target, timeout=BUSY_TIMEOUT)) as dst:
            src.backup(dst)


@dataclass(frozen=True)
class Migrated:
    """What migrate() did: lado.db's schema before and after, and where its copy from before
    is."""

    before: int
    after: int
    backup: Path


class MigrationError(RuntimeError):
    """migrate() did not upgrade lado.db, which keeps its schema `before`; its __cause__ is
    why."""

    def __init__(self, before: int, after: int, backup: Path, reason: str):
        super().__init__(reason)
        self.before, self.after, self.backup, self.reason = before, after, backup, reason


class BackupFailed(MigrationError):
    """The copy before the migration could not be written: nothing was migrated."""


class MigrationFailed(MigrationError):
    """A step of the migration failed: its transaction rolled back; the backup is there."""


def migrate() -> Migrated | None:
    """Upgrade an older lado.db to SCHEMA_VERSION in one transaction: the only place that
    applies MIGRATIONS, so every path that migrates backs lado.db up first, to
    backups/lado.db.schema-<the version before> (an earlier lado.db.schema-* goes; files of
    other names stay). None when there was nothing to migrate (no lado.db, or not an older
    schema). Its caller makes sure no session runs (lado.runtime).
    BackupFailed and MigrationFailed leave lado.db as it was."""
    live = home() / "lado.db"
    if not live.exists():
        return None
    # Not switched to WAL: an older LADO made it so, and one being made (version 0, which
    # nothing migrates) is switched by its maker alone (`_to_wal`).
    conn = _open()
    try:
        conn.execute("BEGIN IMMEDIATE")
        # Read the version inside the lock: another process may have just migrated.
        before = version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version not in MIGRATIONS:
            conn.execute("ROLLBACK")
            return None
        backup = _back_up(live, before)
        try:
            while version in MIGRATIONS:
                for statement in MIGRATIONS[version]:
                    if callable(statement):  # a step of data that SQL alone cannot change
                        statement(conn)
                    else:
                        conn.execute(statement)
                version += 1
            conn.execute(f"PRAGMA user_version = {version}")
            conn.execute("COMMIT")
        except Exception as exc:
            raise MigrationFailed(
                before, SCHEMA_VERSION, backup, f"{type(exc).__name__}: {exc}"
            ) from exc
        return Migrated(before, version, backup)
    finally:
        conn.close()  # rolls back a transaction still open


def _back_up(live: Path, version: int) -> Path:
    """lado.db, as committed, into backups/lado.db.schema-<version>, while migrate() holds
    the write lock: a connection of its own reads it (WAL lets it), as a backup from the
    locked connection would wait for its own lock."""
    backup = backups() / f"lado.db.schema-{version}"
    written = backup.with_name(f"{backup.name}.tmp")
    try:
        backup.parent.mkdir(exist_ok=True)
        written.unlink(missing_ok=True)
        copy_db(live, written)
        written.replace(backup)
    except (OSError, sqlite3.Error) as exc:
        raise BackupFailed(version, SCHEMA_VERSION, backup, str(exc)) from exc
    # The backup is written: an earlier one that stays is no reason not to migrate.
    for other in backup.parent.glob("lado.db.schema-*"):
        if other != backup:
            with suppress(OSError):
                other.unlink()
    return backup


def add_session(session: Session) -> bool:
    """False, with nothing changed, when a session of that name exists already."""
    with connect() as db:
        # created_at to the millisecond, as the events' (the column's default has whole
        # seconds): the container's start compares it with its own (latest_take).
        added = db.execute(
            "INSERT INTO sessions"
            " (name, repo, permission_mode, provider, kits, switched_off, title, project, power,"
            " environment, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?,"
            " strftime('%Y-%m-%d %H:%M:%f', 'now')) ON CONFLICT (name) DO NOTHING",
            (
                session.name,
                session.repo,
                session.permission_mode,
                session.provider,
                json.dumps(session.kits),
                json.dumps(session.without),
                session.title,
                session.project,
                _power_json(session.power),
                json.dumps(session.environment),
            ),
        ).rowcount
    return added == 1


def get_session(name: str) -> Session | None:
    with connect() as db:
        row = db.execute("SELECT * FROM sessions WHERE name = ?", (name,)).fetchone()
    return _session(row) if row else None


def set_title(name: str, title: str | None) -> bool:
    """Store the session's title (None: no title) as it is given; lado.runtime.set_title
    decides what a title is. False when there is no such session."""
    with connect() as db:
        changed = db.execute("UPDATE sessions SET title = ? WHERE name = ?", (title, name)).rowcount
    return changed == 1


def delete_session(name: str) -> None:
    with connect() as db:
        db.execute("DELETE FROM sessions WHERE name = ?", (name,))


def stop_session(name: str, gone: bool = False) -> tuple[list[Agent], int, int]:
    """Mark the session stopped and forget its agents, so their names can be used again;
    their messages and events stay. Messages they never got, and bodies they never read,
    are dropped. `gone`: its runtime was found gone, so a session not stopped yet gets a
    `session_gone` at its last sign of life first. Returns the agents, how many messages
    were dropped and how many open questions were closed."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if gone:
            _session_gone(db, name)
        rows, dropped, questions = _stop_session(db, name, "")
        db.execute("COMMIT")
    return [_agent(r) for r in rows], dropped, questions


def unreceived(name: str) -> int:
    """How many of the session's messages a stop would drop now."""
    with connect() as db:
        return db.execute(
            f"SELECT count(*) FROM messages WHERE session = ? AND {UNRECEIVED}",
            (name, *UNRECEIVED_ARGS),
        ).fetchone()[0]


def open_questions(name: str) -> int:
    """How many open questions of the session a stop would close now."""
    with connect() as db:
        return db.execute(
            "SELECT count(*) FROM messages WHERE session = ? AND kind = ? AND question_state = ?",
            (name, QUESTION, OPEN_QUESTION),
        ).fetchone()[0]


def _session_gone(db: sqlite3.Connection, name: str) -> None:
    """Record, for a session not stopped, that it ended at its last sign of life; before
    _stop_session, which forgets the agents whose hooks tell it."""
    if db.execute(
        "SELECT 1 FROM sessions WHERE name = ? AND stopped_at IS NULL", (name,)
    ).fetchone():
        db.execute(
            "INSERT INTO events (session, agent, kind, created_at) VALUES (?, ?, ?, ?)",
            (name, LADO, SESSION_GONE, _last_alive(db, name)),
        )


def last_alive(name: str) -> str:
    """The session's last sign of life, in events' form ("YYYY-MM-DD HH:MM:SS.SSS", UTC)."""
    with connect() as db:
        return _last_alive(db, name)


def _last_alive(db: sqlite3.Connection, name: str) -> str:
    """When the latest hook of its agents ran; with none, its latest event."""
    seen = db.execute("SELECT max(seen_at) FROM agents WHERE session = ?", (name,)).fetchone()[0]
    if seen:
        at = datetime.datetime.fromtimestamp(seen, datetime.timezone.utc)
        return at.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
    latest = "SELECT max(created_at) FROM events WHERE session = ?"
    return db.execute(latest, (name,)).fetchone()[0] or ""


def latest_take(name: str) -> str | None:
    """When the session was last taken, UTC: its creation or its latest `session_resume`,
    the later; None for no such session."""
    with connect() as db:
        row = db.execute(
            "SELECT max(created_at, coalesce((SELECT max(created_at) FROM events"
            " WHERE session = sessions.name AND kind = ?), '')) FROM sessions WHERE name = ?",
            (SESSION_RESUME, name),
        ).fetchone()
    return row[0] if row else None


def span_events(name: str) -> list[Event]:
    """The session's events that start or end a span it ran (SPAN_EVENTS), oldest first."""
    marks = ", ".join("?" * len(SPAN_EVENTS))
    with connect() as db:
        rows = db.execute(
            "SELECT id, agent, kind, detail, created_at, run FROM events"
            f" WHERE session = ? AND kind IN ({marks}) ORDER BY id",
            (name, *SPAN_EVENTS),
        ).fetchall()
    return [Event(*r) for r in rows]


def _stop_session(db: sqlite3.Connection, name: str, note: str) -> tuple[list, int, int]:
    rows = db.execute(
        "SELECT * FROM agents WHERE session = ? ORDER BY created_at, rowid", (name,)
    ).fetchall()
    for row in rows:
        if row["status"] != STOPPED:
            _add_event(db, name, row["name"], STATUS, STOPPED)
    db.execute("DELETE FROM agents WHERE session = ?", (name,))
    _missed(db, name)
    questions = _close_questions(db, name, state=QUESTION_STOPPED)
    dropped = db.execute(
        f"UPDATE messages SET state = ? WHERE session = ? AND {UNRECEIVED}",
        (DROPPED, name, *UNRECEIVED_ARGS),
    ).rowcount
    db.execute(
        "UPDATE sessions SET stopped_at = strftime('%Y-%m-%d %H:%M:%f', 'now') WHERE name = ?",
        (name,),
    )
    detail = f"{dropped} message{'' if dropped == 1 else 's'} dropped{note}"
    _add_event(db, name, LADO, SESSION_STOP, detail)
    return rows, dropped, questions


def resume_session(session: Session, detail: str) -> bool:
    """Mark the stopped session running again, with the settings of `session`; `detail`
    says what changed. False, with nothing changed, when the session is not stopped (another
    start took it first)."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        taken = db.execute(
            "UPDATE sessions SET stopped_at = NULL, resume_at_start = 0"
            " WHERE name = ? AND stopped_at IS NOT NULL",
            (session.name,),
        ).rowcount
        if not taken:
            db.execute("ROLLBACK")
            return False
        _set_settings(db, session)
        _add_event(db, session.name, LADO, SESSION_RESUME, detail)
        db.execute("COMMIT")
    return True


def stop_for_container() -> list[str]:
    """Mark every session not stopped as stopped, as stop_session does, to be resumed at
    the container's start: one transaction for all. The names, in creation order."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        names = [
            row[0]
            for row in db.execute(
                "SELECT name FROM sessions WHERE stopped_at IS NULL ORDER BY created_at, rowid"
            )
        ]
        for name in names:
            _stop_session(db, name, "; the container stopped")
            db.execute("UPDATE sessions SET resume_at_start = 1 WHERE name = ?", (name,))
        db.execute("COMMIT")
    return names


def resumable() -> list[Session]:
    """The sessions the container's start may resume, in creation order: those its stop
    marked, and those not stopped (the caller keeps the ones whose tmux is gone)."""
    with connect() as db:
        rows = db.execute(
            "SELECT * FROM sessions WHERE resume_at_start = 1 OR stopped_at IS NULL"
            " ORDER BY created_at, rowid"
        ).fetchall()
    return [_session(r) for r in rows]


def give_up_resume(name: str) -> None:
    """A resume at the container's start failed: drop the mark, and stop the session when it
    is not stopped (as a stop that found it gone does), in one go, so it is not tried again."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute(
            "SELECT 1 FROM sessions WHERE name = ? AND stopped_at IS NULL", (name,)
        ).fetchone():
            _session_gone(db, name)
            _stop_session(db, name, "")
        db.execute("UPDATE sessions SET resume_at_start = 0 WHERE name = ?", (name,))
        db.execute("COMMIT")


def fail_resume(old: Session, restored: str) -> None:
    """Stop a session whose resume failed, in one go, dropping the messages its supervisor
    never got, and put back the settings of `old`; `restored` says which."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        _stop_session(db, old.name, f"; settings put back: {restored}" if restored else "")
        _set_settings(db, old)
        db.execute("COMMIT")


def _set_settings(db: sqlite3.Connection, session: Session) -> None:
    db.execute(
        "UPDATE sessions SET permission_mode = ?, provider = ?, kits = ?, switched_off = ?,"
        " power = ?, environment = ? WHERE name = ?",
        (
            session.permission_mode,
            session.provider,
            json.dumps(session.kits),
            json.dumps(session.without),
            _power_json(session.power),
            json.dumps(session.environment),
            session.name,
        ),
    )


def list_sessions() -> list[Session]:
    with connect() as db:
        rows = db.execute("SELECT * FROM sessions ORDER BY created_at, rowid").fetchall()
    return [_session(r) for r in rows]


def project_sessions(project: str) -> list[Session]:
    """The sessions of the project, in creation order."""
    with connect() as db:
        rows = db.execute(
            "SELECT * FROM sessions WHERE project = ? ORDER BY created_at, rowid", (project,)
        ).fetchall()
    return [_session(r) for r in rows]


def sessions_by_start() -> list[Session]:
    """The sessions, the latest started (or resumed) first: by their supervisor's latest
    `spawned` event, which each start and resume writes."""
    with connect() as db:
        rows = db.execute(
            "SELECT s.*, (SELECT max(e.id) FROM events e WHERE e.session = s.name"
            " AND e.agent = 'supervisor' AND e.kind = ?) AS started"
            " FROM sessions s ORDER BY coalesce(started, 0) DESC, s.rowid DESC",
            (SPAWNED,),
        ).fetchall()
    return [_session(r) for r in rows]


def last_session(repo: str) -> Session | None:
    """The session of the folder `repo` started (or resumed) latest, if any."""
    return next((s for s in sessions_by_start() if s.repo == repo), None)


def add_agent(agent: Agent) -> None:
    with connect() as db:
        db.execute(
            "INSERT INTO agents"
            " (session, name, role, cwd, branch, task, status, provider, instance, run,"
            " read_only) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                agent.session,
                agent.name,
                agent.role,
                agent.cwd,
                agent.branch,
                agent.task,
                agent.status,
                agent.provider,
                agent.instance,
                agent.run,
                int(agent.read_only),
            ),
        )


def window_opened(session: str, name: str) -> None:
    """Mark that tmux made the agent's window, now. A row that is gone is no error."""
    with connect() as db:
        db.execute(
            "UPDATE agents SET window_at = strftime('%Y-%m-%d %H:%M:%f', 'now')"
            " WHERE session = ? AND name = ?",
            (session, name),
        )


def set_model(session: str, name: str, model: Choice | None, effort: Choice | None) -> None:
    """Record what the agent's launch chose for its model and effort; None for nothing
    chosen, which is the CLI's default. A row that is gone is no error."""
    values = []
    for choice in (model, effort):
        values += (
            [choice.name, choice.source, choice.detail] if choice else [None, CLI_DEFAULT, None]
        )
    with connect() as db:
        db.execute(
            "UPDATE agents SET model = ?, model_source = ?, model_detail = ?, effort = ?,"
            " effort_source = ?, effort_detail = ? WHERE session = ? AND name = ?",
            (*values, session, name),
        )


def report_model(
    session: str,
    name: str,
    model: str,
    effort: str | None,
    same: Callable[[str, str], bool] = operator.eq,
) -> None:
    """Record the model and effort the agent's CLI named in an event (base.Event): a model
    "" or an effort None it did not name, which stays as it was; an effort "" is the
    model's default one, no name. A name that differs from the agent's is the CLI's own: a
    model's source becomes CLI_CHANGED, an effort's CLI_DEFAULT, with no detail; but a first
    model name (the agent had none), or one that `same(chosen, reported)` says is the chosen
    model's (the agent's provider's Provider.same_model: Claude Code's full name of an alias),
    replaces the name and keeps the source and the detail. Writes nothing when nothing
    changes, so a CLI that names its model in every hook adds no change to the journal."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT model, effort FROM agents WHERE session = ? AND name = ?", (session, name)
        ).fetchone()
        reports = [("model", model)] if model else []
        if effort is not None:
            reports.append(("effort", effort or None))
        sets, values = [], []
        for column, reported in reports:
            if not row or reported == row[column]:
                continue
            kept = column == "model" and (row[column] is None or same(row[column], reported))
            if kept:
                sets.append(f"{column} = ?")
                values.append(reported)
            else:
                sets.append(f"{column} = ?, {column}_source = ?, {column}_detail = NULL")
                values += [reported, CLI_CHANGED if column == "model" else CLI_DEFAULT]
        if sets:
            db.execute(
                f"UPDATE agents SET {', '.join(sets)} WHERE session = ? AND name = ?",
                (*values, session, name),
            )
        db.execute("COMMIT")


def get_agent(session: str, name: str) -> Agent | None:
    with connect() as db:
        row = db.execute(
            "SELECT * FROM agents WHERE session = ? AND name = ?", (session, name)
        ).fetchone()
    return _agent(row) if row else None


def list_agents(session: str) -> list[Agent]:
    with connect() as db:
        rows = db.execute(
            "SELECT * FROM agents WHERE session = ? ORDER BY created_at, rowid", (session,)
        ).fetchall()
    return [_agent(r) for r in rows]


def delete_agent(session: str, name: str) -> None:
    """Forget the agent and close its open questions to the human, in one transaction; its
    messages and events stay in the log."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM agents WHERE session = ? AND name = ?", (session, name))
        _close_questions(db, session, name)
        db.execute("COMMIT")


def _close_questions(
    db: sqlite3.Connection, session: str, sender: str | None = None, state: str = CLOSED
) -> int:
    """Close the open questions of `sender` (default: of every agent of the session), to
    `state`: no agent is left to get their answer. A request for the lead's recommendation
    on one of them still in its queue is dropped. Returns how many were closed."""
    where = "session = ? AND kind = ? AND question_state = ? AND (? IS NULL OR sender = ?)"
    args = (session, QUESTION, OPEN_QUESTION, sender, sender)
    _drop_requests(db, "messages", where, args)
    return db.execute(
        f"UPDATE messages SET question_state = ? WHERE {where}", (state, *args)
    ).rowcount


def agent_ended(session: str, name: str, reason: str) -> list["Message"] | None:
    """The agent's process ended by itself: in one transaction, mark it stopped with an
    ENDED event for `reason`, drop the messages it never got (pending, or typed and not
    confirmed) and close its open questions. None, and nothing changed, when there is no
    such agent or it is stopped already (LADO ending it forgets or stops it before it kills
    its window, lado.runtime). Else the messages dropped, oldest first."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute(
            "SELECT 1 FROM agents WHERE session = ? AND name = ? AND status != ?",
            (session, name, STOPPED),
        ).fetchone():
            db.execute("COMMIT")
            return None
        _add_event(db, session, name, ENDED, reason)
        _set_status(db, session, name, STOPPED)
        where = "session = ? AND recipient = ? AND state IN (?, ?)"
        args = (session, name, PENDING, SENT)
        rows = db.execute(
            f"SELECT {MESSAGE_COLUMNS} FROM messages WHERE {where} ORDER BY id", args
        ).fetchall()
        db.execute(f"UPDATE messages SET state = ? WHERE {where}", (DROPPED, *args))
        if name == LEAD:
            _missed(db, session)
        _close_questions(db, session, name)
        db.execute("COMMIT")
    return [_message(r, state=DROPPED) for r in rows]


def set_status(session: str, name: str, status: str) -> None:
    """Set the agent's status and, if it changed, record a "status" event."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        _set_status(db, session, name, status)
        db.execute("COMMIT")


def set_turn_at(session: str, name: str, at: float) -> None:
    """Record that the agent's latest turn began at `at` (time.time()), its turn-start
    hook's own time. A row that is gone is no error."""
    with connect() as db:
        db.execute(
            "UPDATE agents SET turn_at = ? WHERE session = ? AND name = ?", (at, session, name)
        )


def start_request(
    session: str, agent: str, instance: str, id: str, kind: str
) -> tuple[str, str | None] | None:
    """Record the request `id` of the agent's launch, of `kind` (TOOL_REQUEST), as started,
    committed before it returns: None when it is recorded now; else what was recorded
    before, (STARTED, None) or (ANSWERED, its answer), and nothing is written."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            row = db.execute(
                "SELECT state, answer FROM agent_requests WHERE session = ? AND agent = ?"
                " AND instance = ? AND id = ? AND kind = ?",
                (session, agent, instance, id, kind),
            ).fetchone()
            if row is None:
                db.execute(
                    "INSERT INTO agent_requests"
                    " (session, agent, instance, id, kind, state, answer, at)"
                    " VALUES (?, ?, ?, ?, ?, ?, NULL, ?)",
                    (session, agent, instance, id, kind, STARTED, time.time()),
                )
        except BaseException:
            db.execute("ROLLBACK")
            raise
        db.execute("COMMIT")
    return None if row is None else (row["state"], row["answer"])


def store_request(session: str, agent: str, instance: str, id: str, kind: str, answer: str) -> None:
    """Keep the answer the server gave to the request `id` of the agent's launch, of `kind`
    (HOOK_REQUEST, TOOL_REQUEST), as answered now; within a hook event's transaction, its
    last write."""
    with connect() as db:
        db.execute(
            "INSERT OR REPLACE INTO agent_requests"
            " (session, agent, instance, id, kind, state, answer, at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (session, agent, instance, id, kind, ANSWERED, answer, time.time()),
        )


def stored_request(session: str, agent: str, instance: str, id: str, kind: str) -> str | None:
    """The answer kept for the request `id` of the agent's launch, of `kind`; None when none
    is kept."""
    with connect() as db:
        row = db.execute(
            "SELECT answer FROM agent_requests WHERE session = ? AND agent = ? AND instance = ?"
            " AND id = ? AND kind = ? AND state = ?",
            (session, agent, instance, id, kind, ANSWERED),
        ).fetchone()
    return row["answer"] if row else None


def request_row(
    session: str, agent: str, instance: str, id: str, kind: str
) -> tuple[str, str | None, float] | None:
    """The request `id` of the agent's launch, of `kind`, as recorded: (STARTED or
    ANSWERED, its answer, `at`: time.time() of its last write); None when none is."""
    with connect() as db:
        row = db.execute(
            "SELECT state, answer, at FROM agent_requests WHERE session = ? AND agent = ?"
            " AND instance = ? AND id = ? AND kind = ?",
            (session, agent, instance, id, kind),
        ).fetchone()
    return (row["state"], row["answer"], row["at"]) if row else None


def prune_requests(before: float) -> int:
    """Forget the hook requests and tool calls recorded before `before` (time.time()), a
    call never answered too; how many."""
    with connect() as db:
        return db.execute(
            "DELETE FROM agent_requests WHERE kind IN (?, ?) AND at < ?",
            (HOOK_REQUEST, TOOL_REQUEST, before),
        ).rowcount


def _set_status(db: sqlite3.Connection, session: str, name: str, status: str) -> None:
    # An agent that waits for nothing in particular has no key; one that stops waiting none.
    # A planned resume holds only while the agent takes input: busy, it goes on anyway;
    # waiting or starting, the human acts on it already (schedule_resume). One dropped so was
    # told to no one: it does not count.
    accepts = int(accepts_input(status))
    cur = db.execute(
        "UPDATE agents SET status = ?, waiting_for = NULL,"
        f" resumes = CASE WHEN {accepts} = 0 AND resume_at IS NOT NULL THEN resumes - 1"
        " ELSE resumes END,"
        f" resume_at = CASE WHEN {accepts} THEN resume_at END"
        " WHERE session = ? AND name = ? AND status != ?",
        (status, session, name, status),
    )
    if cur.rowcount:
        _add_event(db, session, name, STATUS, status)


def wait(session: str, name: str, key: str = "") -> None:
    """The agent waits for the human to answer request `key` (a provider's id for it; one
    open request at a time, so a new one replaces the key). Without a key it waits for
    nothing in particular, and a key it already waits for stays: only its answer, or a
    change of status, ends that wait."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        _set_status(db, session, name, WAITING)
        if key:
            db.execute(
                "UPDATE agents SET waiting_for = ? WHERE session = ? AND name = ?",
                (key, session, name),
            )
        db.execute("COMMIT")


def block(session: str, name: str, reason: str) -> None:
    """The agent's CLI will ask the human something before any hook runs: in one
    transaction the agent waits, and a BLOCKED event after its status event says why."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        _set_status(db, session, name, WAITING)
        _add_event(db, session, name, BLOCKED, reason)
        db.execute("COMMIT")


def block_unheard(session: str, name: str, reason: str) -> bool:
    """state.block for an agent still starting that no hook of has run (seen_at 0), in the
    same transaction as that look, so a hook that came meanwhile wins. Whether it waits."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT 1 FROM agents WHERE session = ? AND name = ? AND status = ? AND seen_at = 0",
            (session, name, STARTING),
        ).fetchone()
        if row:
            _set_status(db, session, name, WAITING)
            _add_event(db, session, name, BLOCKED, reason)
        db.execute("COMMIT")
    return row is not None


def block_reasons(session: str) -> dict[str, str]:
    """Per agent name, why its CLI holds it before its first hook: the detail of its latest
    BLOCKED event when no "status" or "spawned" event came after it, so neither a later
    status nor an earlier launch of that name gives the reason."""
    with connect() as db:
        rows = db.execute(
            "SELECT b.agent, b.detail FROM events b WHERE b.id IN (SELECT MAX(id) FROM events"
            " WHERE session = ? AND kind = ? GROUP BY agent) AND NOT EXISTS (SELECT 1 FROM"
            " events s WHERE s.session = b.session AND s.agent = b.agent AND s.id > b.id"
            " AND s.kind IN (?, ?))",
            (session, BLOCKED, STATUS, SPAWNED),
        ).fetchall()
    return {r["agent"]: r["detail"] for r in rows}


# The detail of the agent's latest HOOKS_REFUSED event with no "spawned" event after it: its
# launch is marked refused. Its arguments: (session, name, HOOKS_REFUSED, SPAWNED).
_REFUSED = (
    "SELECT r.detail FROM events r WHERE r.session = ? AND r.agent = ? AND r.kind = ?"
    " AND NOT EXISTS (SELECT 1 FROM events s WHERE s.session = r.session"
    " AND s.agent = r.agent AND s.kind = ? AND s.id > r.id) ORDER BY r.id DESC LIMIT 1"
)


def _refused(db: sqlite3.Connection, session: str, name: str) -> str | None:
    row = db.execute(_REFUSED, (session, name, HOOKS_REFUSED, SPAWNED)).fetchone()
    return row["detail"] if row else None


def refused_reason(session: str, name: str) -> str | None:
    """The notice of the agent's launch marked refused (mark_refused), or None."""
    with connect() as db:
        return _refused(db, session, name)


def refused_reasons(session: str) -> dict[str, str]:
    """Per agent name, the notice of its launch marked refused, as refused_reason."""
    with connect() as db:
        rows = db.execute(
            "SELECT r.agent, r.detail FROM events r WHERE r.id IN (SELECT MAX(id) FROM events"
            " WHERE session = ? AND kind = ? GROUP BY agent) AND NOT EXISTS (SELECT 1 FROM"
            " events s WHERE s.session = r.session AND s.agent = r.agent AND s.id > r.id"
            " AND s.kind = ?)",
            (session, HOOKS_REFUSED, SPAWNED),
        ).fetchall()
    return {r["agent"]: r["detail"] for r in rows}


@dataclass
class Marked:
    """What mark_refused did: `added` the mark now (False: it was there already), and the
    messages it failed."""

    added: bool
    failed: list[Message]


def mark_refused(session: str, name: str, instance: str, notice: str) -> Marked | None:
    """Mark the agent's launch `instance` refused, once, in one transaction: its
    HOOKS_REFUSED event with `notice`, its status waiting, its pending and unconfirmed
    messages failed. None, with nothing changed, when the agent's row names no running
    launch `instance`; Marked(False, []) when it is marked already."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT instance, status FROM agents WHERE session = ? AND name = ?", (session, name)
        ).fetchone()
        if row is None or row["instance"] != instance or row["status"] == STOPPED:
            db.execute("ROLLBACK")
            return None
        if _refused(db, session, name) is not None:
            db.execute("ROLLBACK")
            return Marked(False, [])
        rows = db.execute(
            f"SELECT {MESSAGE_COLUMNS} FROM messages WHERE session = ? AND recipient = ?"
            " AND state IN (?, ?) ORDER BY id",
            (session, name, PENDING, SENT),
        ).fetchall()
        now = time.time()
        db.executemany(
            "UPDATE messages SET state = ?, failed_at = ? WHERE id = ?",
            [(FAILED, now, r["id"]) for r in rows],
        )
        _set_status(db, session, name, WAITING)
        _add_event(db, session, name, HOOKS_REFUSED, notice)
        db.execute("COMMIT")
    return Marked(True, [_message(r, state=FAILED) for r in rows])


def fail_if_refused(session: str, message: int) -> str | None:
    """A pending message to an agent whose launch is marked refused fails now: the mark's
    notice, or None (the message left as it is). Reads only, unless marked: a mark made
    after the read fails the message itself (mark_refused)."""
    with connect() as db:
        row = db.execute(
            "SELECT recipient FROM messages WHERE id = ? AND session = ? AND state = ?",
            (message, session, PENDING),
        ).fetchone()
        notice = _refused(db, session, row["recipient"]) if row else None
        if notice is not None:
            db.execute(
                "UPDATE messages SET state = ?, failed_at = ? WHERE id = ? AND state = ?",
                (FAILED, time.time(), message, PENDING),
            )
    return notice


def resume(session: str, name: str, key: str) -> None:
    """The human answered request `key`: an agent waiting for it, or for no request in
    particular, works again: busy, or background again when it waited from background
    (_waited_from). Any other agent stays as it is, so a late answer cannot undo an idle,
    starting or stopped agent, nor an answer to another request end its wait."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        status = BACKGROUND if _waited_from(db, session, name) == BACKGROUND else BUSY
        cur = db.execute(
            "UPDATE agents SET status = ?, waiting_for = NULL WHERE session = ? AND name = ?"
            " AND status = ? AND (waiting_for IS NULL OR waiting_for = ?)",
            (status, session, name, WAITING, key),
        )
        if cur.rowcount:
            _add_event(db, session, name, STATUS, status)
        db.execute("COMMIT")


def _waited_from(db: sqlite3.Connection, session: str, name: str) -> str | None:
    """The status the agent had before its latest status (its wait, for a waiting agent),
    read from its status events; None when it had none in this launch: a "spawned" event
    after it means an earlier launch of the name."""
    row = db.execute(
        "SELECT p.detail FROM events p WHERE p.session = ? AND p.agent = ? AND p.kind = ?"
        " AND p.id < (SELECT MAX(id) FROM events WHERE session = p.session"
        " AND agent = p.agent AND kind = p.kind)"
        " AND NOT EXISTS (SELECT 1 FROM events s WHERE s.session = p.session"
        " AND s.agent = p.agent AND s.kind = ? AND s.id > p.id)"
        " ORDER BY p.id DESC LIMIT 1",
        (session, name, STATUS, SPAWNED),
    ).fetchone()
    return row["detail"] if row else None


def schedule_resume(session: str, name: str, now: float, delays: tuple[float, ...]) -> int | None:
    """The agent's turn ended on an error that passes by itself: plan to tell it to go on
    after the delay of its next resume, delays[resumes]. Returns that resume's number (1
    for the first), the plan it has when one waits still; None, with its resumes back to 0,
    when it had all of them already."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT resumes, resume_at FROM agents WHERE session = ? AND name = ?", (session, name)
        ).fetchone()
        if row is not None and row["resume_at"] is not None:
            db.execute("COMMIT")
            return row["resumes"]
        done = row["resumes"] if row else 0
        if row is None or done >= len(delays):
            _reset_resumes(db, session, name)
            db.execute("COMMIT")
            return None
        db.execute(
            "UPDATE agents SET resume_at = ?, resumes = ? WHERE session = ? AND name = ?",
            (now + delays[done], done + 1, session, name),
        )
        db.execute("COMMIT")
    return done + 1


def reset_resumes(session: str, name: str) -> None:
    """The agent's turn ended and no resume is planned for it: the next error that passes
    by itself starts again from the first delay."""
    with connect() as db:
        _reset_resumes(db, session, name)


def _reset_resumes(db: sqlite3.Connection, session: str, name: str) -> None:
    # Only a row that changes: an update is a change of the agent for the UI's journal.
    db.execute(
        "UPDATE agents SET resume_at = NULL, resumes = 0 WHERE session = ? AND name = ?"
        " AND (resumes != 0 OR resume_at IS NOT NULL)",
        (session, name),
    )


def take_resume(
    session: str, name: str, now: float, summary: Callable[[int, str], str]
) -> int | None:
    """If the agent takes input and its planned resume is due, queue LADO's message that tells
    it to go on, `summary(resume number, the error its turn ended on)`, and drop the plan,
    in one transaction: a resume is told once, and never lost between the two. Returns the
    message's id, or None for nothing due."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            f"SELECT resumes FROM agents WHERE session = ? AND name = ? AND {ACCEPTS_INPUT_SQL}"
            " AND resume_at <= ?",
            (session, name, now),
        ).fetchone()
        if row is None:
            db.execute("COMMIT")
            return None
        error = db.execute(
            "SELECT detail FROM events WHERE session = ? AND agent = ? AND kind = ?"
            " ORDER BY id DESC LIMIT 1",
            (session, name, TURN_ERROR),
        ).fetchone()
        db.execute(
            "UPDATE agents SET resume_at = NULL WHERE session = ? AND name = ?", (session, name)
        )
        message = db.execute(
            "INSERT INTO messages (session, sender, recipient, summary, body, created_at)"
            " VALUES (?, ?, ?, ?, '', strftime('%Y-%m-%d %H:%M:%f', 'now'))",
            (session, LADO, name, summary(row["resumes"], error["detail"] if error else "")),
        ).lastrowid
        db.execute("COMMIT")
    return message


def seen(session: str, name: str) -> bool:
    """Record that a hook of the agent ran now. The only writer of seen_at, which it sets
    alone: an update of it is no change for the UI (AGENTS_CHANGED). Its failed messages
    that no hook ran after (a dialog swallowed them) go back to the queue, with their
    attempts from 0. When it has messages that failed after its previous hook, why it waits
    (runtime.status_reason, from failed_counts) changes with seen_at: that is recorded as a
    change of the agent, which the UI then shows again. Whether it is the agent's first
    hook (seen_at was 0)."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        before = db.execute(
            "SELECT seen_at FROM agents WHERE session = ? AND name = ?", (session, name)
        ).fetchone()
        db.execute(
            "UPDATE agents SET status = status WHERE session = ? AND name = ? AND EXISTS"
            " (SELECT 1 FROM messages m WHERE m.session = agents.session"
            " AND m.recipient = agents.name AND m.state = ? AND m.failed_at > agents.seen_at)",
            (session, name, FAILED),
        )
        db.execute(
            "UPDATE messages SET state = ?, attempts = 0 WHERE session = ? AND recipient = ?"
            " AND state = ? AND sent_at > (SELECT seen_at FROM agents"
            " WHERE session = ? AND name = ?)",
            (PENDING, session, name, FAILED, session, name),
        )
        db.execute(
            "UPDATE agents SET seen_at = ? WHERE session = ? AND name = ?",
            (time.time(), session, name),
        )
        db.execute("COMMIT")
    return before is not None and not before["seen_at"]


def add_event(
    session: str, agent: str, kind: str, detail: str = "", run: str | None = None
) -> None:
    with connect() as db:
        _add_event(db, session, agent, kind, detail, run)


@dataclass
class Usage:
    """The usage table's rows of a period, counted per kind (USAGE_KINDS): by key, by
    provider, by both, and a gate close's agreement with the lead (1 or 0; a close
    without a recommended choice is not in it)."""

    keys: dict[str, Counter] = field(default_factory=lambda: defaultdict(Counter))
    providers: dict[str, Counter] = field(default_factory=lambda: defaultdict(Counter))
    provider_keys: dict[str, Counter] = field(default_factory=lambda: defaultdict(Counter))
    agrees: dict[str, Counter] = field(default_factory=lambda: defaultdict(Counter))

    def count(self, kind: str) -> int:
        return sum(self.keys[kind].values())


def usage_summary(since: str) -> Usage:
    """The usage of the period from `since` (UTC, `YYYY-MM-DD HH:MM:SS`) on. Reads only."""
    usage = Usage()
    with connect() as db:
        rows = db.execute(
            "SELECT kind, key, provider, agrees, count(*) FROM usage WHERE created_at >= ?"
            " GROUP BY kind, key, provider, agrees",
            (since,),
        ).fetchall()
    for kind, key, provider, agrees, n in rows:
        usage.keys[kind][key] += n
        usage.providers[kind][provider] += n
        usage.provider_keys[kind][provider, key] += n
        if agrees is not None:
            usage.agrees[kind][agrees] += n
    return usage


def usage_start() -> str | None:
    """The time of the usage table's earliest row, UTC to the second; None for none."""
    with connect() as db:
        return db.execute("SELECT substr(min(created_at), 1, 19) FROM usage").fetchone()[0]


def usage_counts(since: str) -> dict:
    """What happened from `since` (UTC, `YYYY-MM-DD HH:MM:SS`) on, for the daily report
    (lado.telemetry): sessions started or resumed, agents spawned per provider, flow runs
    started, gates opened, turns ended on an error. Reads only the usage table, so a
    forgotten session is still counted."""
    usage = usage_summary(since)
    agents = usage.providers[USAGE_AGENT]
    return {
        "sessions": usage.count(USAGE_SESSION) + usage.count(USAGE_RESUME),
        "agents": {provider: n for provider, n in agents.items() if provider},
        "runs": usage.count(USAGE_RUN_START),
        "gates": usage.count(USAGE_GATE_OPEN),
        "turn_errors": usage.count(USAGE_TURN_ERROR),
    }


def _add_event(
    db: sqlite3.Connection,
    session: str,
    agent: str,
    kind: str,
    detail: str,
    run: str | None = None,
    at: str | None = None,
) -> int:
    """Insert an event; returns its id."""
    if at is None:
        cur = db.execute(
            "INSERT INTO events (session, agent, kind, detail, run) VALUES (?, ?, ?, ?, ?)",
            (session, agent, kind, detail, run),
        )
    else:  # the time of a row written with it (_open_gate)
        cur = db.execute(
            "INSERT INTO events (session, agent, kind, detail, run, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (session, agent, kind, detail, run, at),
        )
    return cur.lastrowid or 0


def end_reasons(session: str) -> dict[str, str]:
    """Per agent name, why its process ended last (its latest ENDED event's detail). Only an
    agent that ended by itself is stopped and still listed (agent_ended), so for such an
    agent this is why it stopped."""
    with connect() as db:
        rows = db.execute(
            "SELECT agent, detail FROM events WHERE id IN (SELECT MAX(id) FROM events"
            " WHERE session = ? AND kind = ? GROUP BY agent)",
            (session, ENDED),
        ).fetchall()
    return {r["agent"]: r["detail"] for r in rows}


def has_event(session: str, agent: str, kind: str, detail: str) -> bool:
    with connect() as db:
        row = db.execute(
            "SELECT 1 FROM events WHERE session = ? AND agent = ? AND kind = ? AND detail = ?",
            (session, agent, kind, detail),
        ).fetchone()
    return row is not None


def has_kind(session: str, agent: str, kind: str) -> bool:
    """Whether the agent has an event of `kind` since it was spawned (its latest launch of
    that name)."""
    with connect() as db:
        row = db.execute(
            "SELECT 1 FROM events WHERE session = ? AND agent = ? AND kind = ? AND id > COALESCE("
            "(SELECT MAX(id) FROM events WHERE session = ? AND agent = ? AND kind = ?), 0)",
            (session, agent, kind, session, agent, SPAWNED),
        ).fetchone()
    return row is not None


def list_events(session: str, after: int = 0) -> list[Event]:
    """The session's events with an id above `after`, oldest first."""
    with connect() as db:
        rows = db.execute(
            "SELECT id, agent, kind, detail, created_at, run FROM events"
            " WHERE session = ? AND id > ? ORDER BY id",
            (session, after),
        ).fetchall()
    return [Event(*r) for r in rows]


def last_start_model(session: str) -> str:
    """What the session's supervisor last started on (START_MODEL), "" for no model."""
    with connect() as db:
        row = db.execute(
            "SELECT detail FROM events WHERE session = ? AND kind = ? ORDER BY id DESC LIMIT 1",
            (session, START_MODEL),
        ).fetchone()
    return row["detail"] if row else ""


def run_events(session: str) -> list[Event]:
    """The session's flow run events, oldest first."""
    with connect() as db:
        rows = db.execute(
            "SELECT id, agent, kind, detail, created_at, run FROM events"
            " WHERE session = ? AND run IS NOT NULL ORDER BY id",
            (session,),
        ).fetchall()
    return [Event(*r) for r in rows]


def last_run_event(session: str, run: str) -> Event | None:
    """The run's latest event: since when it is where it is, or when it ended."""
    with connect() as db:
        row = db.execute(
            "SELECT id, agent, kind, detail, created_at, run FROM events"
            " WHERE session = ? AND run = ? ORDER BY id DESC LIMIT 1",
            (session, run),
        ).fetchone()
    return Event(*row) if row else None


def get_note(session: str, note_id: int) -> Note | None:
    with connect() as db:
        row = db.execute(
            f"SELECT {NOTE_COLUMNS} FROM notes WHERE session = ? AND id = ?",
            (session, note_id),
        ).fetchone()
    return Note(*row) if row else None


def get_event(session: str, event_id: int) -> Event | None:
    with connect() as db:
        row = db.execute(
            "SELECT id, agent, kind, detail, created_at, run FROM events"
            " WHERE session = ? AND id = ?",
            (session, event_id),
        ).fetchone()
    return Event(*row) if row else None


def add_run(run: Run, events: list[tuple[str, str, str]], opens: Gate | None = None) -> None:
    """Store a new run, its events (actor, kind, detail) and the gate it waits at, if
    any, in one transaction."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "INSERT INTO runs (session, name, flow, snapshot, kit, task, state, visits, status,"
            " reason, note, note_body, worktree, branch, language) VALUES"
            " (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                run.session,
                run.name,
                run.flow,
                run.snapshot,
                json.dumps(run.kit),
                run.task,
                run.state,
                json.dumps(run.visits),
                run.status,
                run.reason,
                run.note,
                run.note_body,
                run.worktree,
                run.branch,
                run.language,
            ),
        )
        for actor, kind, detail in events:
            _add_event(db, run.session, actor, kind, detail, run.name)
        if opens:
            _open_gate(db, opens)
        db.execute("COMMIT")


def get_run(session: str, name: str) -> Run | None:
    with connect() as db:
        row = db.execute(
            "SELECT * FROM runs WHERE session = ? AND name = ?", (session, name)
        ).fetchone()
    return _run(row) if row else None


def list_runs(session: str, open_only: bool = False) -> list[Run]:
    """The session's runs, oldest first; with `open_only` only active and waiting ones."""
    with connect() as db:
        rows = db.execute(
            "SELECT * FROM runs WHERE session = ? ORDER BY created_at, rowid", (session,)
        ).fetchall()
    runs = [_run(r) for r in rows]
    return [r for r in runs if r.status in OPEN] if open_only else runs


def update_run(
    before: Run,
    after: Run,
    events: list[tuple[str, str, str]],
    opens: Gate | None = None,
    closes: Close | None = None,
    noted: Noted | None = None,
    attachments: Attached = (),
) -> bool:
    """Write `after` and the events (actor, kind, detail) in one transaction, but only if
    the run still has the state, status and visits of `before`: entering a state counts a
    visit, so even a self-loop changes what the next writer compares. Returns whether it
    was written. In the same transaction `closes` closes the run's open gate (nothing is
    written if it names a gate that is not open) and keeps the first of `events` as the
    event of its closing (GATES_CLOSED_EVENT), `after`'s note is kept as `noted` says,
    if given, with the artifacts attached (and as the closed gate's answer note,
    GATES_ANSWER_NOTE), and the gate `opens` is stored after it (its id set), keeping that
    note's id."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        cur = db.execute(
            "UPDATE runs SET state = ?, visits = ?, status = ?, reason = ?, note = ?,"
            " note_body = ? WHERE session = ? AND name = ? AND state = ? AND status = ?"
            " AND visits = ?",
            (
                after.state,
                json.dumps(after.visits),
                after.status,
                after.reason,
                after.note,
                after.note_body,
                before.session,
                before.name,
                before.state,
                before.status,
                json.dumps(before.visits),
            ),
        )
        closed = None
        if cur.rowcount and closes:
            closed = _close_gate(db, before.session, before.name, *closes)
            if closed is False:
                db.execute("ROLLBACK")
                return False
        if cur.rowcount:
            ids = [
                _add_event(db, before.session, actor, kind, detail, before.name)
                for actor, kind, detail in events
            ]
            # The closing's own event comes first (GATES_CLOSED_EVENT).
            if closed and ids:
                db.execute("UPDATE gates SET closed_event = ? WHERE id = ?", (ids[0], closed))
            # The note before the gate, so the gate keeps its id (GATES_NOTE).
            if noted is not None:
                note = db.execute(
                    "INSERT INTO notes (session, run, state, kind, actor, outcome, target,"
                    " summary, body) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        before.session,
                        before.name,
                        *astuple(noted),
                        after.note,
                        after.note_body,
                    ),
                ).lastrowid
                _attach(db, "note", note, attachments)
                if closed:  # GATES_ANSWER_NOTE
                    db.execute("UPDATE gates SET answer_note = ? WHERE id = ?", (note, closed))
                if opens:
                    opens.note_id = note
            if opens:
                _open_gate(db, opens)
        db.execute("COMMIT")
    return bool(cur.rowcount)


def last_note(session: str, run: str) -> Note | None:
    """The run's latest note of any kind: the one its current step got as the previous
    step's note, since each note a step gets is kept when the run moves on."""
    with connect() as db:
        row = db.execute(
            f"SELECT {NOTE_COLUMNS} FROM notes WHERE session = ? AND run = ?"
            " ORDER BY id DESC LIMIT 1",
            (session, run),
        ).fetchone()
    return Note(*row) if row else None


def run_notes(session: str, run: str | None = None) -> list[Note]:
    """Every note of the session's runs (or of `run`), oldest first: the steps they took."""
    with connect() as db:
        rows = db.execute(
            f"SELECT {NOTE_COLUMNS} FROM notes WHERE session = ? AND (? IS NULL OR run = ?)"
            " ORDER BY id",
            (session, run, run),
        ).fetchall()
    return [Note(*r) for r in rows]


def _open_gate(db: sqlite3.Connection, gate: Gate) -> None:
    cur = db.execute(
        "INSERT INTO gates (session, run, state, kind, question, options, note, note_body,"
        " note_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            gate.session,
            gate.run,
            gate.state,
            gate.kind,
            gate.question,
            json.dumps(gate.options),
            gate.note,
            gate.note_body,
            gate.note_id,
        ),
    )
    gate.id = cur.lastrowid or 0
    detail = f"#{gate.id} {gate.kind} at {gate.state}: {gate.question}"
    # The gate's own time: the chat shows an event before a gate of the same time, and a
    # millisecond that turned between the two rows put the gate above its run's move.
    at = db.execute("SELECT created_at FROM gates WHERE id = ?", (gate.id,)).fetchone()[0]
    _add_event(db, gate.session, LADO, GATE_OPEN, detail, gate.run, at)


def _close_gate(
    db: sqlite3.Connection,
    session: str,
    run: str,
    actor: str,
    answer: str,
    comment: str,
    gate_id: int | None,
) -> int | bool | None:
    """Close the run's open gate and return its id; None when there is none to close, or
    False if `gate_id` is given and is not it."""
    row = db.execute(
        "SELECT id FROM gates WHERE session = ? AND run = ? AND answer IS NULL", (session, run)
    ).fetchone()
    if row is None or (gate_id is not None and row["id"] != gate_id):
        return None if gate_id is None else False
    _drop_requests(db, "gates", "id = ?", (row["id"],))
    db.execute(
        "UPDATE gates SET answer = ?, comment = ?, answered_by = ?,"
        " answered_at = strftime('%Y-%m-%d %H:%M:%f', 'now') WHERE id = ?",
        (answer, comment, actor, row["id"]),
    )
    detail = f"#{row['id']} {answer}" + (f": {comment}" if comment else "")
    _add_event(db, session, actor, GATE_ANSWER, detail, run)
    return row["id"]


def get_gate(gate_id: int) -> Gate | None:
    with connect() as db:
        row = db.execute(f"SELECT {GATE_COLUMNS} FROM gates WHERE id = ?", (gate_id,)).fetchone()
    return _gate(row) if row else None


def open_gates(session: str | None = None) -> list[Gate]:
    """The open gates of `session` (default: of all sessions), oldest first."""
    with connect() as db:
        rows = db.execute(
            f"SELECT {GATE_COLUMNS} FROM gates WHERE answer IS NULL"
            " AND (? IS NULL OR session = ?) ORDER BY id",
            (session, session),
        ).fetchall()
    return [_gate(r) for r in rows]


def session_gates(session: str) -> list[Gate]:
    """All gates of `session`, open and closed, oldest first."""
    with connect() as db:
        rows = db.execute(
            f"SELECT {GATE_COLUMNS} FROM gates WHERE session = ? ORDER BY id", (session,)
        )
        return [_gate(r) for r in rows.fetchall()]


@dataclass
class Waits:
    """One thing that waits for the human: an open gate, an open question to the human or
    an agent in `waiting`; exactly one of them is set."""

    session: str
    since: str  # UTC, as lado.db keeps it: when it opened, or the agent got `waiting`
    gate: Gate | None = None
    question: Message | None = None
    agent: Agent | None = None


NOT_STOPPED = "SELECT name FROM sessions WHERE stopped_at IS NULL AND (? IS NULL OR name = ?)"


def waiting_items(session: str | None = None) -> list[Waits]:
    """What waits for the human in `session` (default: in every session), oldest first:
    only in a session not stopped, since nothing in a stopped one can be answered."""
    with connect() as db:
        gates = db.execute(
            f"SELECT {GATE_COLUMNS} FROM gates WHERE answer IS NULL AND session IN ({NOT_STOPPED})",
            (session, session),
        ).fetchall()
        questions = db.execute(
            f"SELECT {MESSAGE_COLUMNS}, session FROM messages WHERE kind = ?"
            f" AND question_state = ? AND session IN ({NOT_STOPPED})",
            (QUESTION, OPEN_QUESTION, session, session),
        ).fetchall()
        # An agent waits since it got `waiting` (STATUS_EVENTS, as status_since says); one
        # with no such event, written without LADO's runtime, since it was added.
        agents = db.execute(
            "SELECT a.*, COALESCE(e.created_at, a.created_at) AS since FROM agents a"
            f" LEFT JOIN ({STATUS_EVENTS}) e ON e.session = a.session AND e.agent = a.name"
            f" WHERE a.status = ? AND a.session IN ({NOT_STOPPED})",
            (*status_events_args(session), WAITING, session, session),
        ).fetchall()
    items = [Waits(r["session"], r["created_at"], gate=_gate(r)) for r in gates]
    items += [Waits(r["session"], r["created_at"], question=_message(r)) for r in questions]
    items += [Waits(r["session"], r["since"], agent=_agent(r)) for r in agents]
    return sorted(items, key=lambda waits: waits.since)


def waiting_for_human(session: str) -> tuple[int, int, int]:
    """What in the session waits for the human (waiting_items), counted: its open gates, its
    open questions to the human and its agents in `waiting`."""
    items = waiting_items(session)
    return (
        sum(w.gate is not None for w in items),
        sum(w.question is not None for w in items),
        sum(w.agent is not None for w in items),
    )


def working_agents(session: str) -> int:
    """Whether something moves in the session: how many of its agents are in `busy`,
    `starting` or `background`."""
    with connect() as db:
        (count,) = db.execute(
            "SELECT COUNT(*) FROM agents WHERE session = ? AND status IN (?, ?, ?)",
            (session, BUSY, STARTING, BACKGROUND),
        ).fetchone()
    return count


def open_gate(session: str, run: str) -> Gate | None:
    """The run's open gate, if it has one."""
    return next((g for g in open_gates(session) if g.run == run), None)


def run_since(session: str) -> dict[str, datetime.datetime]:
    """When each run got into its current state: its latest event (UTC)."""
    with connect() as db:
        rows = db.execute(
            "SELECT run, created_at FROM events WHERE id IN"
            " (SELECT MAX(id) FROM events WHERE session = ? AND run IS NOT NULL GROUP BY run)",
            (session,),
        ).fetchall()
    return {r["run"]: _utc(r["created_at"]) for r in rows}


def _utc(created_at: str) -> datetime.datetime:
    return datetime.datetime.fromisoformat(created_at).replace(tzinfo=datetime.timezone.utc)


# When each agent of `session` (NULL: of every session; `agent` NULL: every agent) got its
# current status: its latest "status" or "spawned" event. The one rule for status_since,
# agent_times and waiting_items; its arguments: status_events_args(session, agent).
STATUS_EVENTS = (
    "SELECT session, agent, created_at FROM events WHERE id IN (SELECT MAX(id) FROM events"
    " WHERE kind IN (?, ?) AND (? IS NULL OR session = ?) AND (? IS NULL OR agent = ?)"
    " GROUP BY session, agent)"
)


def status_events_args(session: str | None, agent: str | None = None) -> tuple:
    return (STATUS, SPAWNED, session, session, agent, agent)


def status_since(session: str) -> dict[str, datetime.datetime]:
    """When each agent got its current status: its latest "status" or "spawned" event (UTC)."""
    with connect() as db:
        rows = db.execute(STATUS_EVENTS, status_events_args(session)).fetchall()
    return {r["agent"]: _utc(r["created_at"]) for r in rows}


def agent_times(
    session: str, agent: str
) -> tuple[datetime.datetime | None, datetime.datetime | None]:
    """When the agent of that name was last spawned and when it got its current status, as
    status_since says (UTC); None for what has no event."""
    with connect() as db:
        spawned = db.execute(
            "SELECT MAX(created_at) FROM events WHERE session = ? AND agent = ? AND kind = ?",
            (session, agent, SPAWNED),
        ).fetchone()[0]
        since = db.execute(STATUS_EVENTS, status_events_args(session, agent)).fetchone()
    return (
        _utc(spawned) if spawned else None,
        _utc(since["created_at"]) if since else None,
    )


MESSAGE_COLUMNS = (
    "id, sender, summary, body, recipient, state, created_at, attempts, sent_at, kind, choices,"
    " free_answer, question_state, answered_by, reply_to, choice, reply_state, channel,"
    " printed_at, (SELECT count(*) FROM attachments WHERE message = messages.id) AS attachments,"
    " recommendation_state, recommendation, recommended_choice, recommendation_disagrees,"
    " recommended_at, recommendation_request"
)


def _message(row: sqlite3.Row, **changed) -> Message:
    """A row of MESSAGE_COLUMNS as a Message, with the `changed` fields."""
    choices = row["choices"]
    message = Message(
        *row[:9],
        kind=row["kind"],
        choices=None if choices is None else json.loads(choices),
        free_answer=bool(row["free_answer"]),
        question_state=row["question_state"],
        answered_by=row["answered_by"],
        reply_to=row["reply_to"],
        choice=row["choice"],
        reply_state=row["reply_state"],
        channel=row["channel"],
        printed_at=row["printed_at"],
        attachments=row["attachments"],
        **_recommendation(row),
    )
    return replace(message, **changed) if changed else message


class NotRunning(Exception):
    """The recipient of a message is not a running agent: no agent of that name, or a
    stopped one."""

    def __init__(self, name: str):
        super().__init__(f'no running agent "{name}"')
        self.name = name


def _check_running(db: sqlite3.Connection, session: str, name: str) -> None:
    """Raise NotRunning unless `name` is a running agent. Called in the transaction that
    queues a message for it: an agent finished in between (deleted, its undelivered
    messages dropped) must not leave one for a later agent of the same name."""
    row = db.execute(
        "SELECT 1 FROM agents WHERE session = ? AND name = ? AND status != ?",
        (session, name, STOPPED),
    ).fetchone()
    if row is None:
        raise NotRunning(name)


def queue_message(
    session: str,
    sender: str,
    recipient: str,
    summary: str,
    body: str = "",
    mark: str = PENDING,
    before_start: bool = False,
    attachments: Attached = (),
) -> int:
    """Store a message in state `mark`: pending, or delivered when it reaches the
    recipient another way (a message to the human, whom the UI shows it): then it is handed
    over now (sent_at), with the artifacts attached. Returns its id.

    A pending message to an agent needs it running (NotRunning), but with `before_start`:
    the supervisor of a session being started, not stored yet, gets it at its first
    hook."""
    sent_at = None if mark == PENDING else time.time()
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if mark == PENDING and recipient != HUMAN and not before_start:
            _check_running(db, session, recipient)
        cur = db.execute(
            "INSERT INTO messages (session, sender, recipient, summary, body, state, sent_at,"
            " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, strftime('%Y-%m-%d %H:%M:%f', 'now'))",
            (session, sender, recipient, summary, body, mark, sent_at),
        )
        _attach(db, "message", cur.lastrowid, attachments)
        db.execute("COMMIT")
        return cur.lastrowid or 0


def _attach(db: sqlite3.Connection, column: str, row_id: int, attachments: Attached) -> None:
    db.executemany(
        f"INSERT INTO attachments ({column}, position, artifact, record) VALUES (?, ?, ?, ?)",
        [(row_id, n, *attached) for n, attached in enumerate(attachments)],
    )


def message_attachments(message_id: int) -> list[tuple[str, str]]:
    """The artifacts attached to a message: (artifact id, record id) each, in order."""
    return _attachments("message", message_id)


def note_attachments(note_id: int) -> list[tuple[str, str]]:
    """The artifacts attached to a run's note: (artifact id, record id) each, in order."""
    return _attachments("note", note_id)


def _attachments(column: str, row_id: int) -> list[tuple[str, str]]:
    with connect() as db:
        rows = db.execute(
            f"SELECT artifact, record FROM attachments WHERE {column} = ? ORDER BY position",
            (row_id,),
        ).fetchall()
    return [tuple(row) for row in rows]


def queue_with_copy(
    session: str,
    sender: str,
    recipient: str,
    summary: str,
    body: str,
    copy_to: str,
    copy_summary: Callable[[int], str],
    attachments: Attached = (),
) -> int:
    """Queue a message with its attachments and, in the same transaction, a copy from LADO
    to `copy_to` whose summary is `copy_summary(id of the message)`, without a body or
    attachments. Returns the message's id; NotRunning, with nothing queued, when the
    recipient does not run. When `copy_to` does not run, there is no copy: it would never
    be delivered."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        _check_running(db, session, recipient)
        insert = (
            "INSERT INTO messages (session, sender, recipient, summary, body, created_at)"
            " VALUES (?, ?, ?, ?, ?, strftime('%Y-%m-%d %H:%M:%f', 'now'))"
        )
        message = db.execute(insert, (session, sender, recipient, summary, body)).lastrowid
        _attach(db, "message", message, attachments)
        with suppress(NotRunning):
            _check_running(db, session, copy_to)
            db.execute(insert, (session, LADO, copy_to, copy_summary(message), ""))
        db.execute("COMMIT")
    return message


def add_question(
    session: str,
    sender: str,
    question: str,
    details: str,
    choices: list[str] | None,
    free_answer: bool,
    attachments: Attached = (),
) -> int:
    """Store an agent's open question to the human, delivered, with the artifacts attached:
    the UI shows it. Returns its id."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        cur = db.execute(
            "INSERT INTO messages (session, sender, recipient, summary, body, state, kind,"
            " choices, free_answer, question_state, sent_at, created_at) VALUES"
            " (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, strftime('%Y-%m-%d %H:%M:%f', 'now'))",
            (
                session,
                sender,
                HUMAN,
                question,
                details,
                DELIVERED,
                QUESTION,
                None if choices is None else json.dumps(choices),
                int(free_answer),
                OPEN_QUESTION,
                time.time(),
            ),
        )
        _attach(db, "message", cur.lastrowid, attachments)
        db.execute("COMMIT")
        return cur.lastrowid or 0


def untold_questions(session: str) -> list[Message]:
    """The session's QUESTION_STOPPED questions no supervisor was told of, oldest first:
    none named them, or the message that did was dropped (a stop or a failed resume before
    the supervisor read it)."""
    with connect() as db:
        rows = db.execute(
            f"SELECT {MESSAGE_COLUMNS} FROM messages WHERE session = ? AND kind = ?"
            " AND question_state = ? AND (answered_by IS NULL OR answered_by IN"
            " (SELECT id FROM messages WHERE state = ?)) ORDER BY id",
            (session, QUESTION, QUESTION_STOPPED, DROPPED),
        ).fetchall()
    return [_message(r) for r in rows]


def tell_questions(
    session: str,
    questions: Sequence[int],
    summary: str,
    body: str,
    attachments: Attached = (),
) -> int:
    """Queue LADO's message to the supervisor of a session being resumed about the stopped
    `questions`, and note it as their `answered_by`, in one transaction. Returns its id."""
    marks = ", ".join("?" * len(questions))
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        notice = db.execute(
            "INSERT INTO messages (session, sender, recipient, summary, body, created_at)"
            " VALUES (?, ?, ?, ?, ?, strftime('%Y-%m-%d %H:%M:%f', 'now'))",
            (session, LADO, LEAD, summary, body),
        ).lastrowid
        _attach(db, "message", notice, attachments)
        db.execute(
            f"UPDATE messages SET answered_by = ? WHERE id IN ({marks})", (notice, *questions)
        )
        db.execute("COMMIT")
    return notice


@dataclass(frozen=True)
class Reply:
    """The human's reply to one open question as it is queued (lado.runtime builds it): its
    message's summary and body, the choice, and the question's outcome, ANSWERED or
    DISMISSED; and the files the human attached, as resolve_attachments gives them."""

    question: int
    summary: str
    body: str
    choice: str | None
    outcome: str
    attachments: Attached = ()


class QuestionClosed(Exception):
    """A question to reply to is not open: answered, dismissed, closed, stopped, or no
    question of the session ("gone")."""

    def __init__(self, question: int, question_state: str):
        super().__init__(f"question #{question} is {question_state}")
        self.question = question
        self.question_state = question_state


def reply_to_questions(session: str, replies: Sequence[Reply]) -> list[int]:
    """Queue the human's replies to open questions, each to the agent that asked it, and set
    each question's outcome, in one transaction, each with its attachments. Returns the
    replies' ids, in order; with nothing changed, QuestionClosed when a question is not
    open and NotRunning when an agent that asked does not run."""
    ids = []
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        # A raise leaves the transaction open: closing the connection rolls it back.
        for reply in replies:
            row = db.execute(
                "SELECT sender, question_state FROM messages"
                " WHERE session = ? AND id = ? AND kind = ?",
                (session, reply.question, QUESTION),
            ).fetchone()
            if row is not None:
                # First, as the asker's question is closed when it is finished.
                _check_running(db, session, row["sender"])
            if row is None or row["question_state"] != OPEN_QUESTION:
                raise QuestionClosed(reply.question, row["question_state"] if row else "gone")
            message = db.execute(
                "INSERT INTO messages (session, sender, recipient, summary, body, reply_to,"
                " choice, created_at) VALUES (?, ?, ?, ?, ?, ?, ?,"
                " strftime('%Y-%m-%d %H:%M:%f', 'now'))",
                (
                    session,
                    HUMAN,
                    row["sender"],
                    reply.summary,
                    reply.body,
                    reply.question,
                    reply.choice,
                ),
            ).lastrowid
            _attach(db, "message", message, reply.attachments)
            _drop_requests(db, "messages", "id = ?", (reply.question,))
            db.execute(
                "UPDATE messages SET question_state = ?, answered_by = ? WHERE id = ?",
                (reply.outcome, message, reply.question),
            )
            ids.append(message)
        db.execute("COMMIT")
    return ids


def check_replies(session: str, agent: str) -> list[int]:
    """At the end of the agent's turn: each message from the human it got and that is not
    checked yet is REPLIED when the agent wrote to the human after it got it (a message or
    a question), else REMINDED. Returns the ids that became REMINDED, for the reminder the
    caller queues. A REMINDED message is decided at the first turn's end after the agent got
    its reminder, while no message from LADO to it waits to be handed over or confirmed:
    REPLIED as above, else MISSING, it replied only in its terminal. So each message gets one
    reminder and one verdict. Answers and dismissals of the agent's questions need no reply.

    "After it got it" compares when each was handed over (sent_at), not ids: the human's
    message gets its id when queued, and the agent may write to the human before it is
    handed over. A message to the human is handed over when stored."""
    wrote = (
        "EXISTS (SELECT 1 FROM messages r WHERE r.session = messages.session"
        " AND r.sender = messages.recipient AND r.recipient = ? AND r.sent_at > messages.sent_at)"
    )
    mine = "session = ? AND sender = ? AND recipient = ? AND state IN (?, ?) AND reply_to IS NULL"
    args = (session, HUMAN, agent, DELIVERED, READ)
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        # The REMINDED ones first: the ones this call reminds have not got their reminder.
        waiting = db.execute(
            "SELECT 1 FROM messages WHERE session = ? AND sender = ? AND recipient = ?"
            " AND state IN (?, ?)",
            (session, LADO, agent, PENDING, SENT),
        ).fetchone()
        if waiting is None:
            db.execute(
                f"UPDATE messages SET reply_state = CASE WHEN {wrote} THEN ? ELSE ? END"
                f" WHERE {mine} AND reply_state = ?",
                (HUMAN, REPLIED, MISSING, *args, REMINDED),
            )
        db.execute(
            f"UPDATE messages SET reply_state = ? WHERE {mine} AND reply_state IS NULL AND {wrote}",
            (REPLIED, *args, HUMAN),
        )
        reminded = [
            row[0]
            for row in db.execute(
                f"SELECT id FROM messages WHERE {mine} AND reply_state IS NULL ORDER BY id", args
            )
        ]
        db.executemany(
            "UPDATE messages SET reply_state = ? WHERE id = ?", [(REMINDED, i) for i in reminded]
        )
        db.execute("COMMIT")
    return reminded


def check_unread(session: str, agent: str) -> list[Message]:
    """At the end of the agent's turn: its messages confirmed (DELIVERED) with something to
    read (TO_READ) that it has not read and was never reminded of, oldest first, marked
    reminded in the same transaction, for the one reminder the caller queues. So each gets at
    most one. A SENT one is not checked: the agent has not had its turn with it yet."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        rows = db.execute(
            f"SELECT {MESSAGE_COLUMNS} FROM messages WHERE session = ? AND recipient = ?"
            f" AND state = ? AND read_reminded = 0 AND {TO_READ} ORDER BY id",
            (session, agent, DELIVERED),
        ).fetchall()
        db.executemany(
            "UPDATE messages SET read_reminded = 1 WHERE id = ?", [(r["id"],) for r in rows]
        )
        db.execute("COMMIT")
    return [_message(r) for r in rows]


# What the lead's recommendation is on: a gate, or a question to the human (a message of
# kind QUESTION). Each with its table and the condition of an open one.
GATE = "gate"
RECOMMENDED = {
    GATE: ("gates", "answer IS NULL"),
    QUESTION: ("messages", f"kind = '{QUESTION}' AND question_state = '{OPEN_QUESTION}'"),
}


def ask_recommendation(
    session: str,
    kind: str,
    item: int,
    summary: str | None,
    body: str,
    attachments: Attached = (),
    before_start: bool = False,
) -> int | None:
    """Ask the lead for its recommendation on the open gate or question `item` (`kind` GATE
    or QUESTION): queue a message from LADO to the lead, pending, with the artifacts
    attached, and mark the item REC_ASKED with the request's id, in one transaction.
    `summary` None: the request goes in a tool's result (a notice), so only the mark.
    Returns the request's id; None for a notice, and with nothing changed when the item is
    not open. NotRunning, with nothing changed, when the lead does not run, but with
    `before_start` (a resumed session's lead, before its first hook)."""
    table, open_ = RECOMMENDED[kind]
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        request = None
        if summary is not None:
            if not before_start:
                _check_running(db, session, LEAD)
            request = db.execute(
                "INSERT INTO messages (session, sender, recipient, summary, body, created_at)"
                " VALUES (?, ?, ?, ?, ?, strftime('%Y-%m-%d %H:%M:%f', 'now'))",
                (session, LADO, LEAD, summary, body),
            ).lastrowid
            _attach(db, "message", request, attachments)
        if not db.execute(
            f"UPDATE {table} SET recommendation_state = ?, recommendation_request = ?"
            f" WHERE session = ? AND id = ? AND {open_}",
            (REC_ASKED, request, session, item),
        ).rowcount:
            db.execute("ROLLBACK")
            return None
        db.execute("COMMIT")
    return request


def recommend(kind: str, item: int, text: str, choice: str | None, disagrees: bool) -> bool:
    """Store the lead's recommendation on the gate or question `item` (`kind` as for
    ask_recommendation), replacing an earlier one, in one conditional update: False, with
    nothing changed, when it is not open (an answer came in between)."""
    table, open_ = RECOMMENDED[kind]
    with connect() as db:
        return bool(
            db.execute(
                f"UPDATE {table} SET recommendation_state = ?, recommendation = ?,"
                " recommended_choice = ?, recommendation_disagrees = ?,"
                " recommended_at = strftime('%Y-%m-%d %H:%M:%f', 'now')"
                f" WHERE id = ? AND {open_}",
                (REC_GIVEN, text, choice, int(disagrees), item),
            ).rowcount
        )


def _drop_requests(db: sqlite3.Connection, table: str, where: str, args: tuple) -> None:
    """Drop the requests for a recommendation still pending in the lead's queue of the
    rows of `table` that `where` selects, which are being closed: the lead never gets them.
    One handed over already stays."""
    db.execute(
        "UPDATE messages SET state = ? WHERE state = ? AND id IN"
        f" (SELECT recommendation_request FROM {table} WHERE {where})",
        (DROPPED, PENDING, *args),
    )


def recommendations_missed(session: str) -> None:
    """At the end of the lead's turn: each open gate and question of the session whose
    recommendation is asked and whose request the lead got (a notice in a tool's result,
    or a message handed over and confirmed) is REC_MISSING. One whose request still waits in
    the queue, or is handed over and not confirmed, stays asked."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        _missed(
            db,
            session,
            "AND (recommendation_request IS NULL OR recommendation_request IN"
            " (SELECT id FROM messages WHERE state IN (?, ?)))",
            (DELIVERED, READ),
        )
        db.execute("COMMIT")


def _missed(db: sqlite3.Connection, session: str, where: str = "", args: tuple = ()) -> None:
    """Every open gate and question of the session whose recommendation is asked, and that
    `where` selects, is REC_MISSING: the lead ended, or the session stops, without it."""
    for table, open_ in RECOMMENDED.values():
        db.execute(
            f"UPDATE {table} SET recommendation_state = ? WHERE session = ? AND {open_}"
            f" AND recommendation_state = ? {where}",
            (REC_MISSING, session, REC_ASKED, *args),
        )


def get_message(session: str, message_id: int) -> Message | None:
    with connect() as db:
        row = db.execute(
            f"SELECT {MESSAGE_COLUMNS} FROM messages WHERE session = ? AND id = ?",
            (session, message_id),
        ).fetchone()
    return _message(row) if row else None


def list_messages(session: str, after: int = 0) -> list[Message]:
    """The session's messages with an id above `after`, oldest first."""
    with connect() as db:
        rows = db.execute(
            f"SELECT {MESSAGE_COLUMNS} FROM messages WHERE session = ? AND id > ? ORDER BY id",
            (session, after),
        ).fetchall()
    return [_message(r) for r in rows]


@dataclass(frozen=True)
class MessageFilter:
    """Which of a session's messages a page of them takes (the UI's chat and Agents tab):
    from or to `with_` and `agent`, ids between the cursors `after` and `before`, and
    `created_at` from `since` to `until`, both in lado.db's form; `until` is exclusive."""

    with_: str | None = None
    agent: str | None = None
    before: int | None = None
    after: int | None = None
    since: str | None = None
    until: str | None = None

    def where(self, cursors: bool = True) -> tuple[str, list]:
        """The SQL condition and its parameters; without the cursors when not `cursors`."""
        terms, params = ["session = ?"], []
        for name in (self.with_, self.agent):
            if name is not None:
                terms.append("(sender = ? OR recipient = ?)")
                params += [name, name]
        if self.since is not None:
            terms.append("created_at >= ?")
            params.append(self.since)
        if self.until is not None:
            terms.append("created_at < ?")
            params.append(self.until)
        if cursors and self.before is not None:
            terms.append("id < ?")
            params.append(self.before)
        if cursors and self.after is not None:
            terms.append("id > ?")
            params.append(self.after)
        return " AND ".join(terms), params


def message_page(
    session: str, where: MessageFilter, limit: int | None = None
) -> tuple[list[Message], bool]:
    """The latest `limit` messages that match (all without a limit), oldest first, and
    whether messages of the same kind and times come before the first of them (the cursors
    aside: a range up to a page still says what lies before it)."""
    condition, params = where.where()
    with connect() as db:
        if limit is None:
            rows = db.execute(
                f"SELECT {MESSAGE_COLUMNS} FROM messages WHERE {condition} ORDER BY id",
                [session, *params],
            ).fetchall()
        else:
            rows = db.execute(
                f"SELECT {MESSAGE_COLUMNS} FROM messages WHERE {condition}"
                " ORDER BY id DESC LIMIT ?",
                [session, *params, limit],
            ).fetchall()[::-1]
        if rows:
            first = rows[0]["id"]
        elif where.before is not None:
            first = where.before
        else:
            first = 0 if where.after is None else where.after + 1
        kind, kind_params = where.where(cursors=False)
        earlier = db.execute(
            f"SELECT EXISTS (SELECT 1 FROM messages WHERE {kind} AND id < ?)",
            [session, *kind_params, first],
        ).fetchone()[0]
    return [_message(r) for r in rows], bool(earlier)


def read_messages(session: str, recipient: str) -> list[Message]:
    """Mark the recipient's handed-over messages (sent or delivered) that have something to
    read (TO_READ: a body or artifacts) read and return them, oldest first. Each one is
    returned once. A sent one is confirmed so: the agent has it in the tool's result, also
    in a turn that goes on from a turn-end hook's output, before anything else confirms it;
    being read, it is out of the sweep's rule (never typed again, never failed)."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        rows = db.execute(
            f"SELECT {MESSAGE_COLUMNS} FROM messages WHERE session = ? AND recipient = ?"
            f" AND state IN (?, ?) AND {TO_READ} ORDER BY id",
            (session, recipient, SENT, DELIVERED),
        ).fetchall()
        db.executemany(
            "UPDATE messages SET state = ? WHERE id = ?", [(READ, r["id"]) for r in rows]
        )
        db.execute("COMMIT")
    return [_message(r, state=READ) for r in rows]


def has_pending(session: str, recipient: str) -> bool:
    """Whether a message waits for `recipient` to be taken (take_pending): a read, no lock."""
    with connect() as db:
        return (
            db.execute(
                "SELECT 1 FROM messages WHERE session = ? AND recipient = ? AND state = ? LIMIT 1",
                (session, recipient, PENDING),
            ).fetchone()
            is not None
        )


def waiting_from(session: str, recipient: str, sender: str) -> Message | None:
    """The oldest message from `sender` that `recipient` has not received: pending, or
    handed over with something to read (TO_READ) and not read; None for none."""
    with connect() as db:
        row = db.execute(
            f"SELECT {MESSAGE_COLUMNS} FROM messages WHERE session = ? AND recipient = ?"
            f" AND sender = ? AND (state = ? OR (state IN (?, ?) AND {TO_READ})) ORDER BY id",
            (session, recipient, sender, PENDING, SENT, DELIVERED),
        ).fetchone()
    return _message(row) if row else None


def take_pending(
    session: str,
    recipient: str,
    mark: str,
    status: str | None = None,
    idle_only: bool = False,
    channel: str | None = None,
    become: str | None = None,
) -> list[Message]:
    """Move all pending messages for `recipient` to `mark`, by `channel`, and return them,
    oldest first; when there are any and `status` is given, set the recipient's status too.
    `idle_only`: take none unless the recipient takes input (ACCEPTS_INPUT: idle or
    background) and no message handed over to it is unconfirmed. Every hand-over to an
    agent takes them so (lado.runtime.hand_over): an agent never has more than one batch of
    sent messages at a time. `become`: set this status first, in the same transaction, and
    keep it whether or not anything is taken (a hook's switch to idle or background:
    lado.hooks._idle).

    Runs in one write transaction, so two concurrent callers never get the same message,
    and no one sees the messages moved without the status that goes with them.
    """
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if become:
            _set_status(db, session, recipient, become)
        if (
            idle_only
            and not db.execute(
                f"SELECT 1 FROM agents WHERE session = ? AND name = ? AND {ACCEPTS_INPUT_SQL}"
                " AND NOT EXISTS (SELECT 1 FROM messages WHERE session = agents.session"
                " AND recipient = agents.name AND state = ?)",
                (session, recipient, SENT),
            ).fetchone()
        ):
            db.execute("COMMIT" if become else "ROLLBACK")
            return []
        rows = db.execute(
            f"SELECT {MESSAGE_COLUMNS} FROM messages"
            " WHERE session = ? AND recipient = ? AND state = ? ORDER BY id",
            (session, recipient, PENDING),
        ).fetchall()
        if rows and _refused(db, session, recipient) is not None:  # mark_refused
            db.execute("COMMIT" if become else "ROLLBACK")
            return []
        # Sent, it is an attempt (lado.runtime.sweep); handed over another way, it is
        # delivered and needs none. An earlier hand-over's print mark goes: only this one's
        # hook may set it (output_printed).
        attempt = 1 if mark == SENT else 0
        db.executemany(
            "UPDATE messages SET state = ?, sent_at = ?, attempts = attempts + ?, channel = ?,"
            " printed_at = NULL WHERE id = ?",
            [(mark, time.time(), attempt, channel, r["id"]) for r in rows],
        )
        if rows and status:
            _set_status(db, session, recipient, status)
        db.execute("COMMIT")
    return [_message(r, state=mark, channel=channel) for r in rows]


@dataclass
class Plan:
    """What to do with an agent's unconfirmed messages (lado.runtime.sweep decides)."""

    # Type its sent and pending messages (again), as one text: by the TYPED channel.
    retype: bool = False
    requeue: list[int] = field(default_factory=list)  # back to pending
    fail: list[int] = field(default_factory=list)
    wait: bool = False  # set the agent waiting


@dataclass
class Swept:
    typed: list[Message]  # marked typed again: type them into the window, as one text
    failed: list[Message]


def sweep(
    session: str, name: str, now: float, decide: Callable[[Agent, list[Message]], Plan]
) -> Swept:
    """Carry out `decide(agent, its sent messages)` in one write transaction, so two
    sweeps never type the same message twice."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT * FROM agents WHERE session = ? AND name = ?", (session, name)
        ).fetchone()
        if row is None:
            db.execute("ROLLBACK")
            return Swept([], [])
        agent = _agent(row)
        query = (
            f"SELECT {MESSAGE_COLUMNS} FROM messages WHERE session = ? AND recipient = ?"
            " AND state IN ({}) ORDER BY id"
        )
        sent = [_message(r) for r in db.execute(query.format("?"), (session, name, SENT))]
        if sent and _refused(db, session, name) is not None:  # mark_refused
            db.execute("ROLLBACK")
            return Swept([], [])
        plan = decide(agent, sent)
        failed = [m for m in sent if m.id in plan.fail]
        db.executemany(
            "UPDATE messages SET state = ?, failed_at = ? WHERE id = ?",
            [(FAILED, now, i) for i in plan.fail] + [(PENDING, None, i) for i in plan.requeue],
        )
        if plan.wait:
            _set_status(db, session, name, WAITING)
        typed = []
        if plan.retype:
            rows = db.execute(query.format("?, ?"), (session, name, SENT, PENDING)).fetchall()
            db.executemany(
                "UPDATE messages SET state = ?, sent_at = ?, attempts = attempts + 1,"
                " channel = ?, printed_at = NULL WHERE id = ?",
                [(SENT, now, TYPED, r["id"]) for r in rows],
            )
            typed = [_message(r, state=SENT, channel=TYPED) for r in rows]
        db.execute("COMMIT")
    return Swept(typed, [replace(m, state=FAILED) for m in failed])


def restart_typed(session: str, name: str) -> bool:
    """The agent's CLI takes input only now (Event.ready): what was typed before that and not
    confirmed starts over from this hook, as a first attempt (lado.runtime._plan). So it waits
    for a prompt that may still hold it, then goes back to the queue. Whether the agent is busy
    for that typing alone: no turn ran, so no hook would end that (lado.hooks)."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        typed = db.execute(
            "UPDATE messages SET attempts = 1, sent_at = (SELECT seen_at FROM agents"
            " WHERE session = ? AND name = ?) WHERE session = ? AND recipient = ? AND state = ?"
            " AND channel = ?",
            (session, name, session, name, SENT, TYPED),
        ).rowcount
        row = db.execute(
            "SELECT status FROM agents WHERE session = ? AND name = ?", (session, name)
        ).fetchone()
        db.execute("COMMIT")
    return bool(typed and row and row["status"] == BUSY)


def confirm_sent(
    session: str, recipient: str, prompt: str, typed: Callable[[Message], str]
) -> None:
    """Mark sent messages as delivered whose typed line, `typed(message)`, is in the prompt
    the agent just received."""
    with connect() as db:
        rows = db.execute(
            f"SELECT {MESSAGE_COLUMNS} FROM messages"
            " WHERE session = ? AND recipient = ? AND state = ?",
            (session, recipient, SENT),
        ).fetchall()
        confirmed = [(DELIVERED, r["id"]) for r in rows if typed(_message(r)) in prompt]
        db.executemany("UPDATE messages SET state = ? WHERE id = ?", confirmed)


def confirm_channel(session: str, recipient: str, channel: str) -> None:
    """Mark the recipient's sent messages that went by `channel` delivered: its CLI says it
    took them, without their lines (lado.hooks: a turn that went on from the hook's
    output)."""
    with connect() as db:
        db.execute(
            "UPDATE messages SET state = ? WHERE session = ? AND recipient = ? AND state = ?"
            " AND channel = ?",
            (DELIVERED, session, recipient, SENT, channel),
        )


def _which(since: float, ids: Collection[int] | None) -> tuple[str, tuple]:
    """The condition on messages of output_not_taken and output_printed, and its values:
    those of `ids`, or without ids those handed over since `since`."""
    if ids is None:
        return "sent_at >= ?", (since,)
    ids = tuple(ids)
    return f"id IN ({', '.join('?' * len(ids)) or 'NULL'})", ids


def output_not_taken(
    session: str, recipient: str, since: float = 0, ids: Collection[int] | None = None
) -> None:
    """The recipient's sent messages that went in a turn-end hook's output (those of `ids`,
    else those handed over since `since`) did not reach its CLI: the turn ended without
    going on from them, or the hook failed before it printed them. They go by the TYPED
    channel from now on, so only their lines confirm them, never a later turn that went on
    from another Stop hook's output."""
    which, values = _which(since, ids)
    with connect() as db:
        db.execute(
            "UPDATE messages SET channel = ? WHERE session = ? AND recipient = ? AND state = ?"
            f" AND channel = ? AND {which}",
            (TYPED, session, recipient, SENT, HOOK_OUTPUT, *values),
        )


def output_printed(
    session: str, recipient: str, since: float = 0, ids: Collection[int] | None = None
) -> None:
    """The recipient's turn-end hook printed the sent messages it carried in its output
    (those of `ids`, the answer's; else those handed over since `since`, as
    output_not_taken takes them): mark them printed (Message.printed_at)."""
    which, values = _which(since, ids)
    with connect() as db:
        db.execute(
            "UPDATE messages SET printed_at = ? WHERE session = ? AND recipient = ?"
            f" AND state = ? AND channel = ? AND {which}",
            (time.time(), session, recipient, SENT, HOOK_OUTPUT, *values),
        )


def drop_undelivered(session: str, recipient: str) -> int:
    """Mark the recipient's pending and unconfirmed messages, and the bodies it never read,
    dropped. Returns how many."""
    with connect() as db:
        cur = db.execute(
            f"UPDATE messages SET state = ? WHERE session = ? AND recipient = ? AND {UNRECEIVED}",
            (DROPPED, session, recipient, *UNRECEIVED_ARGS),
        )
        return cur.rowcount


def drop_pending(session: str, sender: str, recipient: str, summary: str) -> int:
    """Mark the pending messages with this sender, recipient and summary dropped: what they
    ask for is done already. Returns how many."""
    with connect() as db:
        cur = db.execute(
            "UPDATE messages SET state = ? WHERE session = ? AND sender = ? AND recipient = ?"
            " AND summary = ? AND state = ?",
            (DROPPED, session, sender, recipient, summary, PENDING),
        )
        return cur.rowcount


def failed_counts(session: str) -> dict[str, tuple[int, int]]:
    """Per agent, its messages that failed after its latest hook: how many no hook ran after
    at all (swallowed) and how many it ran hooks after without confirming them."""
    with connect() as db:
        rows = db.execute(
            "SELECT m.recipient, SUM(m.sent_at > a.seen_at), SUM(m.sent_at <= a.seen_at)"
            " FROM messages m JOIN agents a ON a.session = m.session AND a.name = m.recipient"
            " WHERE m.session = ? AND m.state = ? AND m.failed_at > a.seen_at"
            " GROUP BY m.recipient",
            (session, FAILED),
        ).fetchall()
    return {r[0]: (r[1], r[2]) for r in rows}


def has_sent(session: str, recipient: str) -> bool:
    """Whether a message typed into the recipient's window is still unconfirmed."""
    with connect() as db:
        row = db.execute(
            "SELECT 1 FROM messages WHERE session = ? AND recipient = ? AND state = ?",
            (session, recipient, SENT),
        ).fetchone()
    return row is not None


def _agent(row: sqlite3.Row) -> Agent:
    return Agent(
        session=row["session"],
        name=row["name"],
        role=row["role"],
        cwd=row["cwd"],
        branch=row["branch"],
        task=row["task"],
        status=row["status"],
        provider=row["provider"],
        instance=row["instance"],
        run=row["run"],
        seen_at=row["seen_at"],
        waiting_for=row["waiting_for"],
        resume_at=row["resume_at"],
        resumes=row["resumes"],
        read_only=bool(row["read_only"]),
        created_at=row["created_at"],
        window_at=row["window_at"],
        model=row["model"],
        model_source=row["model_source"],
        model_detail=row["model_detail"],
        effort=row["effort"],
        effort_source=row["effort_source"],
        effort_detail=row["effort_detail"],
        turn_at=row["turn_at"],
    )


def _run(row: sqlite3.Row) -> Run:
    return Run(
        session=row["session"],
        name=row["name"],
        flow=row["flow"],
        snapshot=row["snapshot"],
        kit=json.loads(row["kit"]),
        task=row["task"],
        state=row["state"],
        worktree=row["worktree"],
        branch=row["branch"],
        visits=json.loads(row["visits"]),
        status=row["status"],
        reason=row["reason"],
        note=row["note"],
        note_body=row["note_body"],
        language=row["language"],
        created_at=row["created_at"],
    )


def _gate(row: sqlite3.Row) -> Gate:
    return Gate(
        session=row["session"],
        run=row["run"],
        state=row["state"],
        kind=row["kind"],
        question=row["question"],
        options=json.loads(row["options"]),
        note=row["note"],
        note_body=row["note_body"],
        id=row["id"],
        answer=row["answer"],
        comment=row["comment"],
        answered_by=row["answered_by"],
        created_at=row["created_at"],
        answered_at=row["answered_at"],
        note_id=row["note_id"],
        attachments=row["attachments"],
        closed_event=row["closed_event"],
        answer_note=row["answer_note"],
        **_recommendation(row),
    )


def _recommendation(row: sqlite3.Row) -> dict:
    """The recommendation fields of a gate's or a message's row (RECOMMENDATION)."""
    return {
        "recommendation_state": row["recommendation_state"],
        "recommendation": row["recommendation"],
        "recommended_choice": row["recommended_choice"],
        "recommendation_disagrees": bool(row["recommendation_disagrees"]),
        "recommended_at": row["recommended_at"],
        "recommendation_request": row["recommendation_request"],
    }


def list_marketplaces() -> list[Marketplace]:
    with connect() as db:
        rows = db.execute("SELECT * FROM marketplaces ORDER BY name").fetchall()
    return [_marketplace(row) for row in rows]


def get_marketplace(name: str) -> Marketplace | None:
    with connect() as db:
        row = db.execute("SELECT * FROM marketplaces WHERE name = ?", (name,)).fetchone()
    return _marketplace(row) if row else None


def add_marketplace(name: str, url: str) -> bool:
    """False, with nothing changed, when a marketplace of that name exists already."""
    with connect() as db:
        added = db.execute(
            "INSERT OR IGNORE INTO marketplaces (name, url) VALUES (?, ?)", (name, url)
        ).rowcount
    return added == 1


def update_marketplace(
    name: str, *, enabled: bool | None = None, updated_at: str | None = None
) -> None:
    """Set what is given of a marketplace: whether it is enabled, when it was updated."""
    with connect() as db:
        if enabled is not None:
            db.execute("UPDATE marketplaces SET enabled = ? WHERE name = ?", (enabled, name))
        if updated_at is not None:
            db.execute("UPDATE marketplaces SET updated_at = ? WHERE name = ?", (updated_at, name))


def delete_marketplace(name: str) -> bool:
    """False when there is no marketplace of that name."""
    with connect() as db:
        return db.execute("DELETE FROM marketplaces WHERE name = ?", (name,)).rowcount == 1


def list_kits() -> list[InstalledKit]:
    with connect() as db:
        rows = db.execute("SELECT * FROM kits ORDER BY name").fetchall()
    return [InstalledKit(**dict(row)) for row in rows]


def get_kit(name: str) -> InstalledKit | None:
    with connect() as db:
        row = db.execute("SELECT * FROM kits WHERE name = ?", (name,)).fetchone()
    return InstalledKit(**dict(row)) if row else None


def add_kit(kit: InstalledKit) -> bool:
    """False, with nothing changed, when a kit of that name is installed already. An
    incomplete row is an IntegrityError (not OR IGNORE: that would pass over CHECK too)."""
    with connect() as db:
        added = db.execute(
            'INSERT INTO kits (name, address, tag, "commit", folder, marketplace) '
            "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (name) DO NOTHING",
            (kit.name, kit.address, kit.tag, kit.commit, kit.folder, kit.marketplace),
        ).rowcount
    return added == 1


def replace_kit(name: str, address: str, tag: str, commit: str) -> bool:
    """Move kit `name`, installed from git, to another version; where it came from and
    when it was installed stay. False when no kit of that name is installed."""
    with connect() as db:
        changed = db.execute(
            'UPDATE kits SET address = ?, tag = ?, "commit" = ?, '
            "updated_at = datetime('now') WHERE name = ?",
            (address, tag, commit, name),
        ).rowcount
    return changed == 1


def delete_kit(name: str) -> bool:
    """False when no kit of that name is installed."""
    with connect() as db:
        return db.execute("DELETE FROM kits WHERE name = ?", (name,)).rowcount == 1


# The local artifact store's rows (lado.artifacts_local), as dicts of their columns: only
# that store calls these. An artifact with its latest record is a pair (artifact, record).
ArtifactRows = tuple[dict, dict]


def write_artifact(
    session: str, scope: str, name: str, title: str | None, record: dict
) -> tuple[ArtifactRows, bool]:
    """Add a record (its columns but id, artifact, session and seq) to the artifact, made
    when there is none, in one transaction; a title given replaces the artifact's. The
    artifact with the new record, and whether its hash equals the previous record's."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT id FROM artifacts WHERE session = ? AND scope = ? AND name = ?",
            (session, scope, name),
        ).fetchone()
        if row is None:
            artifact = uuid.uuid4().hex
            db.execute(
                "INSERT INTO artifacts (id, session, scope, name, title, created_by)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (artifact, session, scope, name, title, record["author"]),
            )
        else:
            artifact = row["id"]
            if title is not None:
                db.execute("UPDATE artifacts SET title = ? WHERE id = ?", (title, artifact))
        previous = db.execute(
            "SELECT seq, hash FROM artifact_records WHERE artifact = ? ORDER BY seq DESC LIMIT 1",
            (artifact,),
        ).fetchone()
        columns = {
            **record,
            "id": uuid.uuid4().hex,
            "artifact": artifact,
            "session": session,
            "seq": previous["seq"] + 1 if previous else 1,
        }
        names = ", ".join(columns)
        db.execute(
            f"INSERT INTO artifact_records ({names}) VALUES ({', '.join('?' * len(columns))})",
            tuple(columns.values()),
        )
        rows = _artifact_rows(db, "WHERE r.id = ?", (columns["id"],))[0]
        db.execute("COMMIT")
    return rows, previous is not None and previous["hash"] == record["hash"]


def _artifact_rows(db: sqlite3.Connection, where: str, args: tuple) -> list[ArtifactRows]:
    """Artifacts with a record each (the latest, or the one `where` names), by scope and name."""
    rows = db.execute(
        "SELECT a.id, a.session, a.scope, a.name, a.title, r.* FROM artifacts a"
        f" JOIN artifact_records r ON r.artifact = a.id {where} ORDER BY a.scope, a.name",
        args,
    ).fetchall()
    split = 5  # the artifact's columns, then the record's
    return [
        (
            dict(zip(row.keys()[:split], tuple(row)[:split], strict=True)),
            dict(zip(row.keys()[split:], tuple(row)[split:], strict=True)),
        )
        for row in rows
    ]


LATEST_RECORD = "r.seq = (SELECT max(seq) FROM artifact_records WHERE artifact = a.id)"


def latest_artifact(session: str, scope: str, name: str) -> ArtifactRows | None:
    with connect() as db:
        found = _artifact_rows(
            db,
            f"WHERE a.session = ? AND a.scope = ? AND a.name = ? AND {LATEST_RECORD}",
            (session, scope, name),
        )
    return found[0] if found else None


def artifact_by_id(artifact_id: str) -> ArtifactRows | None:
    """An artifact with its latest record."""
    with connect() as db:
        found = _artifact_rows(db, f"WHERE a.id = ? AND {LATEST_RECORD}", (artifact_id,))
    return found[0] if found else None


def artifact_record(record_id: str) -> ArtifactRows | None:
    """A record with its artifact."""
    with connect() as db:
        found = _artifact_rows(db, "WHERE r.id = ?", (record_id,))
    return found[0] if found else None


def list_artifacts(session: str, scope: str | None = None) -> list[ArtifactRows]:
    """The session's artifacts (or one scope's) with their latest records."""
    with connect() as db:
        return _artifact_rows(
            db,
            f"WHERE a.session = ? AND (? IS NULL OR a.scope = ?) AND {LATEST_RECORD}",
            (session, scope, scope),
        )


def remove_artifacts(session: str) -> int:
    """Delete the session's artifacts with their records. Returns how many artifacts."""
    with connect() as db:
        return db.execute("DELETE FROM artifacts WHERE session = ?", (session,)).rowcount


def artifact_hashes() -> set[str]:
    """The content hashes some record refers to."""
    with connect() as db:
        return {row[0] for row in db.execute("SELECT DISTINCT hash FROM artifact_records")}


def artifact_counts() -> tuple[int, int]:
    """How many artifacts and records there are."""
    with connect() as db:
        return db.execute(
            "SELECT (SELECT count(*) FROM artifacts), (SELECT count(*) FROM artifact_records)"
        ).fetchone()


def _marketplace(row: sqlite3.Row) -> Marketplace:
    return Marketplace(row["name"], row["url"], bool(row["enabled"]), row["updated_at"])


def _session(row: sqlite3.Row) -> Session:
    return Session(
        row["name"],
        row["repo"],
        row["permission_mode"],
        row["provider"],
        json.loads(row["kits"]),
        json.loads(row["switched_off"]),
        row["stopped_at"],
        row["created_at"],
        row["title"],
        bool(row["resume_at_start"]),
        row["project"],
        PowerTable.from_json(row["power"]) if row["power"] else None,
        json.loads(row["environment"]),
    )


def _power_json(power: PowerTable | None) -> str | None:
    return power.to_json() if power else None


@dataclass(frozen=True)
class Project:
    id: str
    title: str | None
    created_at: str  # UTC, YYYY-MM-DD HH:MM:SS
    author_name: str | None = None  # the commit author: both or neither
    author_email: str | None = None


def _project(row: sqlite3.Row) -> Project:
    return Project(
        row["id"], row["title"], row["created_at"], row["author_name"], row["author_email"]
    )


@contextmanager
def creating_project(id: str, title: str | None) -> Iterator[None]:
    """Add a project that stays only when the block ends without an error (its folder is
    made there): the insert waits in a transaction until then, and a taken id raises
    sqlite3.IntegrityError before the block runs."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            db.execute("INSERT INTO projects (id, title) VALUES (?, ?)", (id, title))
            yield
        except BaseException:
            db.execute("ROLLBACK")
            raise
        db.execute("COMMIT")


def get_project(id: str) -> Project | None:
    with connect() as db:
        row = db.execute("SELECT * FROM projects WHERE id = ?", (id,)).fetchone()
    return _project(row) if row else None


def list_projects() -> list[Project]:
    """Every project, by id."""
    with connect() as db:
        rows = db.execute("SELECT * FROM projects ORDER BY id").fetchall()
    return [_project(row) for row in rows]


def set_project_title(id: str, title: str | None) -> bool:
    """False when there is no such project. Its sessions are touched too: the journal sends
    each with the new title (SessionInfo.project_title), as `projects` is not journaled."""
    with connect() as db:
        found = db.execute("UPDATE projects SET title = ? WHERE id = ?", (title, id)).rowcount == 1
        db.execute("UPDATE sessions SET project = project WHERE project = ?", (id,))
        return found


def set_project_author(id: str, name: str | None, email: str | None) -> Project | None:
    """Set the commit author of the project `id` (None and None: clear it): the project as
    saved, or None when there is no such project."""
    with connect() as db:
        db.execute(
            "UPDATE projects SET author_name = ?, author_email = ? WHERE id = ?",
            (name, email, id),
        )
        row = db.execute("SELECT * FROM projects WHERE id = ?", (id,)).fetchone()
    return _project(row) if row else None


def delete_project(id: str) -> bool:
    """False when there was no such project."""
    with connect() as db:
        return db.execute("DELETE FROM projects WHERE id = ?", (id,)).rowcount == 1


def project_variables(id: str) -> dict[str, str]:
    """The project's variables, by name; none for an unknown project."""
    with connect() as db:
        rows = db.execute(
            "SELECT name, value FROM project_variables WHERE project = ? ORDER BY name", (id,)
        ).fetchall()
    return {row["name"]: row["value"] for row in rows}


def set_project_variable(id: str, name: str, value: str) -> None:
    """Set the project's variable, over its old value."""
    with connect() as db:
        db.execute(
            "INSERT INTO project_variables (project, name, value) VALUES (?, ?, ?)"
            " ON CONFLICT(project, name) DO UPDATE SET value = excluded.value",
            (id, name, value),
        )


def unset_project_variable(id: str, name: str) -> bool:
    """False when the project had no such variable."""
    with connect() as db:
        return (
            db.execute(
                "DELETE FROM project_variables WHERE project = ? AND name = ?", (id, name)
            ).rowcount
            == 1
        )


# The human's model servers and configured models (lado.model_settings keeps their rules).


class NameTaken(Exception):
    """A model server's or a model's name another one has, ignoring case: `name` is its."""

    def __init__(self, name: str):
        super().__init__(name)
        self.name = name


@dataclass(frozen=True)
class ModelServer:
    id: str
    name: str
    address: str
    kind: str
    apis: tuple[str, ...]
    created_at: str  # UTC, YYYY-MM-DD HH:MM:SS


@dataclass(frozen=True)
class ConfiguredModel:
    id: str
    name: str
    cli: str
    model: str
    server: str  # the id of its ModelServer
    created_at: str  # UTC, YYYY-MM-DD HH:MM:SS


@dataclass(frozen=True)
class ModelRef:
    """A reference to a model of the agent CLI `cli`: external (`model_id`, a configured
    model's id) or built-in (`builtin`, the model as the CLI names it), exactly one of them."""

    cli: str
    model_id: str | None
    builtin: str | None


@dataclass(frozen=True)
class ModelsRemoved:
    """The configured models removed, by name ignoring case, and the agent CLIs whose default
    was one of them, cleared in the same transaction, by name."""

    names: list[str]
    cleared: list[str]


def _model_server(row: sqlite3.Row) -> ModelServer:
    return ModelServer(
        row["id"],
        row["name"],
        row["address"],
        row["kind"],
        tuple(json.loads(row["apis"])),
        row["created_at"],
    )


def _configured_model(row: sqlite3.Row) -> ConfiguredModel:
    return ConfiguredModel(
        row["id"], row["name"], row["cli"], row["model"], row["server"], row["created_at"]
    )


def _taken(db: sqlite3.Connection, table: str, name: str) -> NameTaken | None:
    """NameTaken naming the entry of `table` whose name is `name` ignoring case."""
    row = db.execute(f"SELECT name FROM {table} WHERE folded = ?", (name.casefold(),)).fetchone()
    return NameTaken(row["name"]) if row else None


def add_model_server(
    id: str, name: str, address: str, kind: str, apis: Sequence[str]
) -> ModelServer:
    """Save a model server; NameTaken when another has its name ignoring case."""
    with connect() as db:
        try:
            db.execute(
                "INSERT INTO model_servers (id, name, folded, address, kind, apis)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (id, name, name.casefold(), address, kind, json.dumps(list(apis))),
            )
        except sqlite3.IntegrityError:
            taken = _taken(db, "model_servers", name)
            if taken is None:
                raise
            raise taken from None
        row = db.execute("SELECT * FROM model_servers WHERE id = ?", (id,)).fetchone()
    return _model_server(row)


def replace_model_server(id: str, address: str, kind: str, apis: Sequence[str]) -> bool:
    """Replace a saved server's address, type and APIs; False when there is no such server.
    Its models keep referring to it."""
    with connect() as db:
        return (
            db.execute(
                "UPDATE model_servers SET address = ?, kind = ?, apis = ? WHERE id = ?",
                (address, kind, json.dumps(list(apis)), id),
            ).rowcount
            == 1
        )


def model_servers() -> list[ModelServer]:
    """Every saved model server, by name ignoring case."""
    with connect() as db:
        rows = db.execute("SELECT * FROM model_servers ORDER BY folded, id").fetchall()
    return [_model_server(row) for row in rows]


def model_server(name: str) -> ModelServer | None:
    """The saved model server named `name` ignoring case."""
    with connect() as db:
        row = db.execute(
            "SELECT * FROM model_servers WHERE folded = ?", (name.casefold(),)
        ).fetchone()
    return _model_server(row) if row else None


def remove_model_server(id: str) -> bool:
    """False when there was no such server; sqlite3.IntegrityError while a model refers to
    it."""
    with connect() as db:
        return db.execute("DELETE FROM model_servers WHERE id = ?", (id,)).rowcount == 1


@dataclass(frozen=True)
class GitServer:
    id: str
    address: str  # the root, e.g. https://gitlab.corp.ru
    host: str  # host[:port]
    kind: str
    login: str | None  # None: saved unchecked
    added_at: str  # UTC, YYYY-MM-DD HH:MM:SS
    author_name: str | None = None  # the commit author: both or neither
    author_email: str | None = None


def _git_server(row: sqlite3.Row) -> GitServer:
    return GitServer(
        row["id"],
        row["address"],
        row["host"],
        row["kind"],
        row["login"],
        row["added_at"],
        row["author_name"],
        row["author_email"],
    )


class HostTaken(Exception):
    """A git server holds the host name of the one to save on another port: `server`."""

    def __init__(self, server: GitServer):
        super().__init__(server.address)
        self.server = server


def save_git_server(id: str, address: str, host: str, kind: str, login: str | None) -> GitServer:
    """Save a git server under `id`, or, when one of `host` is saved, replace its address,
    kind and login, keeping its id and commit author: the server as saved. HostTaken, nothing
    saved, when a server of the address's host name is saved on another port
    (lado.git_servers.check_host, checked again here inside the write against an add at the
    same moment)."""
    hostname = urllib.parse.urlsplit(address).hostname
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        for row in db.execute("SELECT * FROM git_servers WHERE host != ?", (host,)).fetchall():
            if urllib.parse.urlsplit(row["address"]).hostname == hostname:
                db.execute("ROLLBACK")
                raise HostTaken(_git_server(row))
        db.execute(
            "INSERT INTO git_servers (id, address, host, kind, login) VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT(host) DO UPDATE SET address = excluded.address,"
            " kind = excluded.kind, login = excluded.login",
            (id, address, host, kind, login),
        )
        row = db.execute("SELECT * FROM git_servers WHERE host = ?", (host,)).fetchone()
        db.execute("COMMIT")
    return _git_server(row)


def git_servers() -> list[GitServer]:
    """Every saved git server, by host."""
    with connect() as db:
        rows = db.execute("SELECT * FROM git_servers ORDER BY host").fetchall()
    return [_git_server(row) for row in rows]


def git_server_by_host(host: str) -> GitServer | None:
    with connect() as db:
        row = db.execute("SELECT * FROM git_servers WHERE host = ?", (host,)).fetchone()
    return _git_server(row) if row else None


def set_git_server_author(id: str, name: str | None, email: str | None) -> GitServer | None:
    """Set the commit author of the git server `id` (None and None: clear it): the server as
    saved, or None when there is no such server."""
    with connect() as db:
        db.execute(
            "UPDATE git_servers SET author_name = ?, author_email = ? WHERE id = ?",
            (name, email, id),
        )
        row = db.execute("SELECT * FROM git_servers WHERE id = ?", (id,)).fetchone()
    return _git_server(row) if row else None


def remove_git_server(id: str) -> bool:
    """False when there was no such server."""
    with connect() as db:
        return db.execute("DELETE FROM git_servers WHERE id = ?", (id,)).rowcount == 1


@dataclass(frozen=True)
class Author:
    """A commit author: a name and an email, checked by lado.commit_authors.check."""

    name: str
    email: str


def commit_author() -> Author | None:
    """LADO's own commit author, None when it has none."""
    with connect() as db:
        row = db.execute("SELECT name, email FROM commit_author").fetchone()
    return Author(row["name"], row["email"]) if row else None


def set_commit_author(name: str, email: str) -> None:
    """Write LADO's commit author, over any before."""
    with connect() as db:
        db.execute(
            "INSERT INTO commit_author (id, name, email) VALUES (1, ?, ?)"
            " ON CONFLICT(id) DO UPDATE SET name = excluded.name, email = excluded.email",
            (name, email),
        )


def clear_commit_author() -> bool:
    """False when LADO had no commit author."""
    with connect() as db:
        return db.execute("DELETE FROM commit_author").rowcount == 1


class ModelsChanged(Exception):
    """The models on a server are not the ones confirmed: `names` are the ones on it now, by
    name ignoring case."""

    def __init__(self, names: list[str]):
        super().__init__(", ".join(names))
        self.names = names


def _clear_defaults_on(db: sqlite3.Connection, where: str, value: str) -> list[str]:
    """Delete the defaults on the models matching `where` (a condition on `value`), inside the
    caller's transaction: the agent CLIs cleared, by name."""
    rows = db.execute(
        "SELECT cli FROM cli_defaults WHERE model_id IN"
        f" (SELECT id FROM models WHERE {where} = ?) ORDER BY cli",
        (value,),
    ).fetchall()
    db.execute(
        f"DELETE FROM cli_defaults WHERE model_id IN (SELECT id FROM models WHERE {where} = ?)",
        (value,),
    )
    return [row["cli"] for row in rows]


def remove_model_server_with_models(
    id: str, confirmed: Collection[str] | None = None
) -> ModelsRemoved | None:
    """Remove the server of id `id`, every configured model on it and the defaults on them, in
    one transaction: what was removed; None when there was no such server. With `confirmed`,
    ModelsChanged and nothing removed unless the models on it are those names, ignoring
    case."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        rows = db.execute(
            "SELECT name FROM models WHERE server = ? ORDER BY folded", (id,)
        ).fetchall()
        names = [row["name"] for row in rows]
        if confirmed is not None and {n.casefold() for n in names} != {
            n.casefold() for n in confirmed
        }:
            db.execute("ROLLBACK")
            raise ModelsChanged(names)
        cleared = _clear_defaults_on(db, "server", id)
        db.execute("DELETE FROM models WHERE server = ?", (id,))
        if db.execute("DELETE FROM model_servers WHERE id = ?", (id,)).rowcount != 1:
            db.execute("ROLLBACK")
            return None
        db.execute("COMMIT")
    return ModelsRemoved(names, cleared)


def add_model(name: str, cli: str, model: str, server: str) -> ConfiguredModel:
    """Save a configured model on the server of id `server`, under a new id; NameTaken when
    another has its name ignoring case, sqlite3.IntegrityError for a server not saved."""
    with connect() as db:
        taken = _taken(db, "models", name)
        if taken is not None:
            raise taken
        try:
            db.execute(
                "INSERT INTO models (id, folded, name, cli, model, server)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (uuid.uuid4().hex[:12], name.casefold(), name, cli, model, server),
            )
        except sqlite3.IntegrityError:
            taken = _taken(db, "models", name)
            if taken is None:
                raise
            raise taken from None
        row = db.execute("SELECT * FROM models WHERE folded = ?", (name.casefold(),)).fetchone()
    return _configured_model(row)


def model_server_by_id(id: str) -> ModelServer | None:
    """The saved model server of id `id`."""
    with connect() as db:
        row = db.execute("SELECT * FROM model_servers WHERE id = ?", (id,)).fetchone()
    return _model_server(row) if row else None


def models() -> list[ConfiguredModel]:
    """Every configured model, by name ignoring case."""
    with connect() as db:
        rows = db.execute("SELECT * FROM models ORDER BY folded").fetchall()
    return [_configured_model(row) for row in rows]


def model(name: str) -> ConfiguredModel | None:
    """The configured model named `name` ignoring case."""
    with connect() as db:
        row = db.execute("SELECT * FROM models WHERE folded = ?", (name.casefold(),)).fetchone()
    return _configured_model(row) if row else None


def model_by_id(id: str) -> ConfiguredModel | None:
    """The configured model of id `id`."""
    with connect() as db:
        row = db.execute("SELECT * FROM models WHERE id = ?", (id,)).fetchone()
    return _configured_model(row) if row else None


def models_on(server: str) -> list[ConfiguredModel]:
    """The configured models on the server of id `server`, by name ignoring case."""
    with connect() as db:
        rows = db.execute(
            "SELECT * FROM models WHERE server = ? ORDER BY folded", (server,)
        ).fetchall()
    return [_configured_model(row) for row in rows]


def rename_model(name: str, new: str) -> bool:
    """Rename the configured model named `name` ignoring case to `new`, its CLI, model and
    server kept; False when there is none, NameTaken when another has `new` ignoring case."""
    with connect() as db:
        try:
            return (
                db.execute(
                    "UPDATE models SET name = ?, folded = ? WHERE folded = ?",
                    (new, new.casefold(), name.casefold()),
                ).rowcount
                == 1
            )
        except sqlite3.IntegrityError:
            taken = _taken(db, "models", new)
            if taken is None:
                raise
            raise taken from None


def remove_model(name: str) -> ModelsRemoved | None:
    """Remove the configured model named `name` ignoring case and the default on it, in one
    transaction: what was removed; None when there is no such model."""
    folded = name.casefold()
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT name FROM models WHERE folded = ?", (folded,)).fetchone()
        if row is None:
            db.execute("ROLLBACK")
            return None
        cleared = _clear_defaults_on(db, "folded", folded)
        db.execute("DELETE FROM models WHERE folded = ?", (folded,))
        db.execute("COMMIT")
    return ModelsRemoved([row["name"]], cleared)


def cli_defaults() -> list[ModelRef]:
    """Every agent CLI's default model, by CLI."""
    with connect() as db:
        rows = db.execute("SELECT * FROM cli_defaults ORDER BY cli").fetchall()
    return [ModelRef(row["cli"], row["model_id"], row["builtin"]) for row in rows]


def set_cli_default(ref: ModelRef) -> None:
    """Make `ref` its agent CLI's default model, replacing the one it had;
    sqlite3.IntegrityError for a model not saved, or a reference that is not exactly one of
    external and built-in."""
    with connect() as db:
        db.execute(
            "INSERT INTO cli_defaults (cli, model_id, builtin) VALUES (?, ?, ?)"
            " ON CONFLICT (cli) DO UPDATE SET model_id = excluded.model_id,"
            " builtin = excluded.builtin",
            (ref.cli, ref.model_id, ref.builtin),
        )


def clear_cli_default(cli: str) -> bool:
    """Clear the default model of the agent CLI `cli`; False when it had none."""
    with connect() as db:
        return db.execute("DELETE FROM cli_defaults WHERE cli = ?", (cli,)).rowcount == 1
