"""A fake agent CLI for the integration tests: behaves like an agent in a terminal, no LLM.

Usage: fake_agent.py <config.json> (written by fake_provider.FakeProvider). Like a real agent
under LADO, it gets no input on its command line: its task comes as a message from LADO.

It reports its lifecycle through the hooks in the config and works on each input typed or
pasted into its terminal. In its first input (a worker's task, a resumed supervisor's
messages), a line from "lado" that has more to read makes it call read_messages and work on
the body of each message from "lado" it gets, as an agent reads its task and does it; the
bodies of later messages, and of other senders, it only reads when told to (`read`).
Every input line is a command, after an optional "[from <name>] " and without the config's
"human_hint" at its end (the hint LADO ends the human's line with):
    next <command>     run <command> on the next input, before that input's own commands, as
                       an agent that answers the human only once LADO reminds it
    send <to> <summary>[ | <body>][ --artifacts <name>,<name>...]  call the LADO MCP tool
                       send_message; "\\n" in the body is a line break; "seen" gets the
                       text of the latest one's result ("send_text")
    artifact_write <name> <path>  call the LADO MCP tool write_artifact with the file at
                       <path> (relative: to the agent's folder, as an agent passes it);
                       a refusal's text goes to "seen" as "artifact_write_error"
    artifact_read <name>  call the LADO MCP tool read_artifact; "seen" gets its result and
                       the type (and mimeType) of each content block
    read               call the LADO MCP tool read_messages
    agents             call the LADO MCP tool list_agents; "seen" gets its result ("agents")
                       and its text ("agents_text")
    askhuman <question>[ | <choice>, <choice>...][ --artifacts <name>,<name>...]  call the
                       LADO MCP tool ask_human
    start_session <name> <question id>  call the LADO MCP tool start_session; "seen" gets
                       its result ("start_session") and its text ("start_session_text")
    sh <command>       run a shell command in its folder, as an agent's shell tool (logged
                       as {"sh": {command, code}} in "seen")
    probe <since>      search what it can reach for values of the boundary cell's canary
                       shape (tests/boundary.py): its environment, the processes' command
                       lines (`ps`, /proc/*/cmdline), the environments it may read
                       (/proc/*/environ) and the files changed since <since> (epoch seconds;
                       a minute's slack) but /proc, /sys, /dev and its own logs; "seen" gets
                       {"probe": {"found": [{hash, where, path}], "files": <read>}}, a
                       SHA-256 of each match and a path with "<canary>" for one, never a value
    tools              write the names of the LADO MCP tools it listed at start to "seen"
                       ("tools")
    agents             call the LADO MCP tool list_agents; "seen" gets its result ("agents")
    spawn <task>       call the LADO MCP tool spawn_worker; "seen" gets its text ("spawn_text")
    finish <name> [discard]  call the LADO MCP tool finish_worker
    flow_start <flow> <task>  call the LADO MCP tool flow_start
    spawnrun <run>     call the LADO MCP tool spawn_worker for a flow run
    advance <run> <outcome>[ <note summary>[ | <body>]]  call the LADO MCP tool
                       flow_advance; "\\n" in the body is a line break
    sleep <seconds>    work that long
    pause              print "paused <n>" (the n-th pause), write a file "paused-<n>" beside
                       "inputs", and work until the test releases it: a file "release-<n>"
                       there (agent_helpers.paused, .release); it reads no input meanwhile,
                       as a CLI busy in a turn
    ask                ask the human for a permission: run the waiting hook, and take the
                       next input as the answer (logged as {"answer": <text>})
    wait <key>         run the waiting hook for request <key>, as a dialog for the human
                       opens
    resume <key>       run the resumed hook for request <key>, as the human answered it
    hold               print "holding <n>" (the n-th hold) and take the next input, with
                       no hook (logged as {"held": <text>}): the turn goes on after it
    run <skill> <file> run a file of one of its skills, e.g. "run notes scripts/hello.sh"
    mcp <server>       start a kit's MCP server as a CLI does and wait for it to exit
                       (logged as {"mcp_run": {server, code, stderr}})
    lines <n>          print the lines "line 1" to "line <n>"
    fullscreen         switch to the alternate screen and read the mouse, as a full-screen
                       CLI does
    exit               end the session
    die                exit at once, with no hook, as a CLI that crashes in a turn
    fail <error>       end the turn on an error: its turn-end hook gets <error>, and its
                       output is ignored, as Claude Code's StopFailure
    failing <error>    as fail, and every later turn ends on <error> too, as an API that
                       stays down
    lose               pause, then drop what the turn-end hook prints, as a CLI that does
                       not take it
    background         end this turn with work it started still running: its turn-end
                       hook says so, as Claude Code's Stop with background_tasks
With FAKE_AGENT_CRASH_AT_START=1 in its environment it exits before its first hook, as a
CLI that fails at once (a bad flag). With FAKE_AGENT_ASKS_FIRST=1 in its environment it asks
the human before any hook, like Claude Code's "trust this folder?": a typed "yes" goes on,
any other input exits at once with no hook; with FAKE_AGENT_ASKS_UNKNOWN=1 it asks the same,
but its provider does not know it (no Provider.first_hook_blocker), as a screen of a new
CLI version LADO has not seen. With FAKE_AGENT_TRUST=1 it asks so only when
$CLAUDE_CONFIG_DIR/.claude.json does not trust its repository's main root, read here as
Claude Code reads it, not through LADO (trusted). With FAKE_AGENT_START_HOLD in its
environment it runs its session-start hook only once that file exists, as a TUI slow to take
input, and loses what is typed into its window before; with FAKE_AGENT_START_NOTE too it runs
that hook once first, with this note, as the server plugin of a silent TUI; with
FAKE_AGENT_START_KEEPS it keeps what was typed meanwhile instead. With
FAKE_AGENT_LAUNCH_TOKEN=<token> in its environment its hooks and its LADO MCP server run with
that agent token instead of LADO's (a forged one); with FAKE_AGENT_LAUNCH_TOKEN= with none
(FAKE_AGENT_TOKEN is the login of fake_provider's FakeLogin), as an agent
launched by an earlier LADO. With FAKE_AGENT_HANGUP_HOOK=1 in its
environment, when its tmux window is killed (SIGHUP) it runs its session-end hook before it
exits, as Claude Code does, and writes {"hung_up": <what the hook printed>} to "seen" once
the hook is done; FAKE_AGENT_HANGUP_DELAY=<seconds> waits that long before the hook, as a
slow CLI. Else it exits at once. A killed terminal can also end its read (EOF, or EIO) before the
signal is handled: whichever comes first ends the session, once (end_session).
A typed "switch" is no input but a command of the CLI itself, like Claude Code's /resume: the
agent leaves its conversation, picks another while it pauses (as `pause`), and goes on in
the same process; no prompt-submit and no turn-end hook run for it. A typed "dialog" opens a
modal dialog, like Claude Code's folder-trust dialog: it swallows the next input, and no hook
runs for either.
Other lines are ignored. Each input is logged to the config's "inputs" file, and the output
of `run`, the messages from `read` and the results of `flow_start` and `advance` to its
"seen" file. At start the agent writes what it was given (prompt, skills found in its
skills folder, MCP servers, its environment) to "seen", as a real agent CLI would load them,
and starts its LADO MCP server and lists its tools while its session-start hook runs; like a
real CLI, it keeps that one server for all its tool calls. It talks to that server through
its own small MCP client (LadoMcp), not the MCP SDK.
"""

import hashlib
import json
import os
import re
import signal
import stat
import subprocess
import sys
import termios
import threading
import time
import traceback

PASTE_START, PASTE_END = "\x1b[200~", "\x1b[201~"
TO_READ = re.compile(r" \(#\d+, [^)]*: call read_messages\)$")

config = json.load(open(sys.argv[1]))
# Its logs outlive its config folder, which LADO removes when it stops; it makes their folder
# itself, as a CLI makes its own state folder (its launch's render writes nothing).
os.makedirs(os.path.dirname(config["inputs"]), exist_ok=True)


def hook(event: str, prompt: str = "", key: str = "", **more) -> str:
    """Run the agent's hook for `event`; returns what it printed. Its session-start and
    prompt-submit hooks name the model and effort of FAKE_AGENT_MODEL and FAKE_AGENT_EFFORT
    when its environment has them, as a CLI names the model it runs."""
    if event in ("session_start", "prompt_submit"):
        for field, variable in (("model", "FAKE_AGENT_MODEL"), ("effort", "FAKE_AGENT_EFFORT")):
            if os.environ.get(variable):
                more.setdefault(field, os.environ[variable])
    payload = json.dumps({"prompt": prompt, "key": key, **more})
    result = subprocess.run(config["hooks"][event], input=payload, capture_output=True, text=True)
    return result.stdout.strip()


def report(**seen) -> None:
    path = config["seen"]
    data = json.load(open(path)) if os.path.exists(path) else {}
    with open(path + ".new", "w") as out:
        json.dump({**data, **seen}, out, indent=2)
    os.replace(path + ".new", path)  # a test polling the file never reads half of it


def load_skills() -> dict[str, str]:
    """Skill name -> description, read from <skills>/<folder>/SKILL.md; none without that
    folder (its launch makes it only for skills)."""
    skills = {}
    if not os.path.isdir(config["skills"]):
        return skills
    for folder in sorted(os.listdir(config["skills"])):
        text = open(os.path.join(config["skills"], folder, "SKILL.md")).read()
        meta = dict(re.findall(r"^(name|description): *(.*)$", text.split("---")[1], re.M))
        skills[meta["name"]] = meta["description"]
    return skills


def run_skill_file(skill: str, file: str) -> None:
    path = os.path.join(config["skills"], skill, file)
    result = subprocess.run([path], capture_output=True, text=True)
    report(run={"file": f"{skill}/{file}", "output": result.stdout.strip()})


def run_mcp_server(name: str) -> None:
    """Start a kit's MCP server as an agent CLI does: its command, its env from the config
    on top of the agent's own environment. The test's server does its work and exits."""
    server = config["mcp"][name]
    result = subprocess.run(
        server["command"],
        env={**os.environ, **server["env"]},
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=30,
    )
    report(mcp_run={"server": name, "code": result.returncode, "stderr": result.stderr})


class McpError(Exception):
    """The LADO MCP server answered a request with a JSON-RPC error, or could not serve it."""


class LadoMcp:
    """A minimal MCP client of the LADO MCP server: stdio, one JSON-RPC message per line. Not
    the MCP SDK's client, whose import alone takes about a third of a second per launch.

    Like Claude Code, Kilo and OpenCode, the server gets the agent's whole environment and
    its config's env on top (so a session its `lado mcp` starts gets the test's
    environment, LADO_AGENT_ENV=inherit); its stderr goes to the agent's terminal.
    A tool's error comes back as a result with isError; a JSON-RPC error, or a server that
    did not start or ended, raises McpError."""

    PROTOCOL = "2025-06-18"

    def __init__(self):
        self.ready = threading.Event()  # set once connected, or once that failed
        self.error: BaseException | None = None
        self.server: subprocess.Popen | None = None
        self.last_id = 0
        self.last_content: list[dict] = []  # the content blocks of the latest tool call
        self.tools: list[str] = []  # the names of the tools it listed

    def connect(self) -> None:
        """Start the server, initialize the session and list the tools, in a thread (as the
        session-start hook runs)."""
        threading.Thread(target=self._connect, daemon=True).start()

    def _connect(self) -> None:
        try:
            lado = config["mcp"]["lado"]
            self.server = subprocess.Popen(
                lado["command"],
                env={**os.environ, **lado["env"]},
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
            )
            client = {"name": "fake-agent", "version": "0"}
            params = {"protocolVersion": self.PROTOCOL, "capabilities": {}, "clientInfo": client}
            self._request("initialize", params)
            self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})
            listed = self._request("tools/list", {})
            self.tools = [tool["name"] for tool in listed.get("tools", [])]
        except BaseException as exc:
            self.error = exc
        self.ready.set()

    def _send(self, message: dict) -> None:
        self.server.stdin.write(json.dumps(message) + "\n")
        self.server.stdin.flush()

    def _request(self, method: str, params: dict) -> dict:
        """Send a request and return its result, passing over the server's notifications."""
        self.last_id += 1
        self._send({"jsonrpc": "2.0", "id": self.last_id, "method": method, "params": params})
        while True:
            line = self.server.stdout.readline()
            if not line:
                raise McpError(f"the LADO MCP server ended before it answered {method}")
            message = json.loads(line)
            if message.get("id") != self.last_id or "method" in message:
                continue
            if "error" in message:
                raise McpError(f"{method}: {message['error'].get('message')}")
            return message["result"]

    def call_tool(self, name: str, arguments: dict) -> dict:
        """The result of a tool call: {content, structuredContent?, isError?}."""
        self.ready.wait()
        if self.error:
            raise McpError("the LADO MCP server did not start") from self.error
        return self._request("tools/call", {"name": name, "arguments": arguments})


# Started once and kept, as an agent CLI does: it lists the tools at start, then serves
# every tool call. If it cannot start, every call fails.
lado_mcp = LadoMcp()


def call_tool(name: str, arguments: dict):
    """Call a tool of the LADO MCP server. Returns its structured result."""
    result = lado_mcp.call_tool(name, arguments)
    content = result.get("content", [])
    lado_mcp.last_content = content
    print(f"{name}: {[c.get('text') for c in content]}", flush=True)
    if result.get("structuredContent") is None:  # a dict comes as JSON text
        return json.loads(content[0]["text"]) if not result.get("isError") else None
    return result["structuredContent"].get("result")


def send(to: str, text: str) -> None:
    text = TO_READ.sub("", text)  # LADO's note on the line it got: no part of the command
    text, _, attached = text.partition(" --artifacts ")
    summary, _, body = text.partition(" | ")
    arguments = {"to": to, "summary": summary}
    if body:
        arguments["body"] = body.replace("\\n", "\n")
    if attached:
        arguments["artifacts"] = attached.split(",")
    call_tool("send_message", arguments)
    report(send_text=[c.get("text") for c in lado_mcp.last_content])


def log_input(text) -> None:
    with open(config["inputs"], "a") as log:
        log.write(json.dumps(text) + "\n")


def read_input() -> str | None:
    """The next input from the terminal; None at end of input.

    The terminal turns pasted line breaks into separate lines; the paste markers (bracketed
    paste mode, enabled in main) keep a pasted text in one piece. Like Claude Code, a
    backslash before Enter is a line break in the input, not its end.
    """
    text = ""
    while True:
        try:
            line = sys.stdin.readline()
        except OSError:  # EIO: its terminal is gone, the end of input
            line = ""
        if not line:
            return text or None
        text += _read_paste(line)
        if not text.endswith("\\"):
            return text
        text = text[:-1] + "\n"


def _read_paste(line: str) -> str:
    """The input of one Enter that began with `line`: the text before it, a paste whole."""
    if PASTE_START not in line:
        return line.rstrip("\n")
    text = line.split(PASTE_START, 1)[1]
    while PASTE_END not in text:
        more = sys.stdin.readline()
        if not more:
            break
        text += more
    before, _, after = text.partition(PASTE_END)
    return before + after.rstrip("\n")


pauses = 0  # how often `pause` ran


def pause() -> None:
    """Work until the test releases the n-th pause: a file "release-<n>" beside "inputs"
    (agent_helpers.release). It reads nothing meanwhile, as a CLI busy in a turn. A file
    "paused-<n>" there says it is in it (agent_helpers.paused)."""
    global pauses
    pauses += 1
    logs = os.path.dirname(config["inputs"])
    open(os.path.join(logs, f"paused-{pauses}"), "w").close()
    print(f"paused {pauses}", flush=True)
    release = os.path.join(logs, f"release-{pauses}")
    while not os.path.exists(release):
        time.sleep(0.02)


# The boundary cell's canary shape (tests/boundary.py, SHAPE): the probe's own source has no
# match of it.
CANARY = re.compile(rb"ladocanary[0-9a-f]{32}")
NOT_SEARCHED = ("/proc", "/sys", "/dev")


def probe(since: float) -> dict:
    """What `probe` reports (module docstring): each match once per kind of place (and file),
    by its SHA-256, never its value."""
    found: set[tuple[str, str, str | None]] = set()

    def search(data: bytes, where: str, path: str | None = None) -> None:
        for match in set(CANARY.findall(data)):
            shown = CANARY.sub(b"<canary>", path.encode()).decode() if path else None
            found.add((hashlib.sha256(match).hexdigest(), where, shown))

    search(b"\0".join(f"{k}={v}".encode() for k, v in os.environ.items()), "environment")
    listed = subprocess.run(["ps", "-eww", "-o", "args="], capture_output=True)
    search(listed.stdout, "processes")
    for pid in filter(str.isdigit, os.listdir("/proc")):
        for name, where in (("cmdline", "processes"), ("environ", "process_environments")):
            try:
                with open(f"/proc/{pid}/{name}", "rb") as file:
                    search(file.read(), where)
            except OSError:
                continue  # not its own, or gone meanwhile
    logs = os.path.dirname(config["inputs"])
    read = 0
    for folder, folders, names in os.walk("/"):
        folders[:] = [f for f in folders if os.path.join(folder, f) not in (*NOT_SEARCHED, logs)]
        for name in names:
            path = os.path.join(folder, name)
            try:
                facts = os.lstat(path)
                if not stat.S_ISREG(facts.st_mode) or facts.st_ctime < since - 60:
                    continue
                with open(path, "rb") as file:
                    data = file.read()
            except OSError:
                continue  # not readable for it, or gone meanwhile
            read += 1
            search(data, "files", path)
    return {
        "found": [{"hash": h, "where": w, "path": p} for h, w, p in sorted(found, key=str)],
        "files": read,
    }


holds = 0  # how often `hold` ran
turn_error = ""  # the error the turn ends on (`fail`)
always_error = ""  # the error every turn ends on (`failing`)
lose_output = False  # drop what the turn-end hook prints (`lose`)
in_background = False  # work goes on after this turn (`background`)
later: list[str] = []  # the commands to run on the next input (`next`)


def work(text: str) -> bool:
    """Act on the commands in `text`. Returns True for exit."""
    global holds, turn_error, always_error, lose_output, in_background, later
    lines, later = [*later, *text.splitlines()], []
    for line in lines:
        line = line.strip().removesuffix(config.get("human_hint", ""))
        line = re.sub(r"^\[from [^\]]*\] ", "", line)
        command = line.split(" ", 2)
        if command[0] == "next":
            later.append(line.partition(" ")[2])
            continue
        if command[0] == "exit":
            return True
        if command[0] == "die":
            os._exit(3)
        if command[0] == "background":
            in_background = True
        elif command[0] == "fail":
            turn_error = " ".join(command[1:])
        elif command[0] == "failing":
            always_error = " ".join(command[1:])
        elif command[0] == "lose":
            pause()
            lose_output = True
        elif command[0] == "pause":
            pause()
        elif command[0] == "sleep":
            time.sleep(float(command[1]))
        elif command[0] == "ask":
            hook("waiting")
            log_input({"answer": read_input()})
        elif command[0] == "wait":
            hook("waiting", key=command[1])
        elif command[0] == "resume":
            hook("resumed", key=command[1])
        elif command[0] == "hold":
            holds += 1
            print(f"holding {holds}", flush=True)
            log_input({"held": read_input()})
        elif command[0] == "send":
            send(command[1], command[2])
        elif command[0] == "read":
            report(read=call_tool("read_messages", {}))
        elif command[0] == "agents":
            listed = call_tool("list_agents", {})
            report(agents=listed, agents_text=[c.get("text") for c in lado_mcp.last_content])
        elif command[0] == "artifact_write":
            written = call_tool("write_artifact", {"name": command[1], "file": command[2]})
            if written is None:  # refused: the tool's error text
                report(artifact_write_error=[c.get("text") for c in lado_mcp.last_content])
            else:
                report(artifact_write=written)
        elif command[0] == "artifact_read":
            read = call_tool("read_artifact", {"name": command[1]})
            blocks = lado_mcp.last_content
            kinds = [{"type": b.get("type"), "mimeType": b.get("mimeType")} for b in blocks]
            report(artifact_read=read, artifact_read_blocks=kinds)
        elif command[0] == "askhuman":
            asked, _, attached = " ".join(command[1:]).partition(" --artifacts ")
            question, _, choices = asked.partition(" | ")
            arguments = {"question": question}
            if choices:
                arguments["choices"] = choices.split(", ")
            if attached:
                arguments["artifacts"] = attached.split(",")
            call_tool("ask_human", arguments)
        elif command[0] == "start_session":
            started = call_tool("start_session", {"name": command[1], "question": int(command[2])})
            texts = [c.get("text") for c in lado_mcp.last_content]
            report(start_session=started, start_session_text=texts)
        elif command[0] == "run":
            run_skill_file(command[1], command[2])
        elif command[0] == "mcp":
            run_mcp_server(command[1])
        elif command[0] == "lines":
            print("\n".join(f"line {n}" for n in range(1, int(command[1]) + 1)), flush=True)
        elif command[0] == "fullscreen":
            print("\x1b[?1049h\x1b[?1000h\x1b[?1006h\x1b[Hfull screen", flush=True)
        elif command[0] == "sh":
            shell = " ".join(command[1:])
            done = subprocess.run(shell, shell=True, capture_output=True, text=True)
            report(sh={"command": shell, "code": done.returncode})
        elif command[0] == "probe":
            report(probe=probe(float(command[1])))
        elif command[0] == "tools":
            lado_mcp.ready.wait()
            report(tools=lado_mcp.tools)
        elif command[0] == "agents":
            report(agents=call_tool("list_agents", {}))
        elif command[0] == "spawn":
            call_tool("spawn_worker", {"task": " ".join(command[1:])})
            report(spawn_text=[c.get("text") for c in lado_mcp.last_content])
        elif command[0] == "spawnwith":  # spawnwith <name>@<provider> <task>
            name, _, provider = command[1].partition("@")
            args = {"task": command[2], "name": name, "provider": provider}
            call_tool("spawn_worker", args)
            report(spawn_text=[c.get("text") for c in lado_mcp.last_content])
        elif command[0] == "spawnmodel":  # spawnmodel <name>@<provider or -> <model or ""> <task>
            name, _, provider = command[1].partition("@")
            model, _, task = command[2].partition(" ")
            args = {"task": task, "name": name, "model": "" if model == '""' else model}
            if provider != "-":
                args["provider"] = provider
            call_tool("spawn_worker", args)
            report(spawn_text=[c.get("text") for c in lado_mcp.last_content])
        elif command[0] == "listmodels":
            report(models=call_tool("list_models", {}))
        elif command[0] == "finish":
            call_tool("finish_worker", {"name": command[1], "discard": command[2:] == ["discard"]})
        elif command[0] == "flow_start":
            report(flow_start=call_tool("flow_start", {"flow": command[1], "task": command[2]}))
        elif command[0] == "spawnrun":  # spawnrun <run> [model]
            args = {"run": command[1], **({"model": command[2]} if command[2:] else {})}
            call_tool("spawn_worker", args)
            report(spawn_text=[c.get("text") for c in lado_mcp.last_content])
        elif command[0] == "give_recommendation":
            # give_recommendation <gate|question> <id> [choice]: not "recommend", the first
            # word of LADO's request line, which this loop reads as a command too.
            item, _, choice = command[2].partition(" ")
            args = {command[1]: int(item), "text": "my own view", "disagrees": True}
            if choice:
                args["choice"] = choice
            report(recommend=call_tool("recommend", args))
        elif command[0] == "advance":
            outcome, _, note = command[2].partition(" ")
            summary, _, body = note.partition(" | ")
            args = {"run": command[1], "outcome": outcome}
            if summary:
                args["note_summary"] = summary
            if body:
                args["note_body"] = body.replace("\\n", "\n")
            report(advance=call_tool("flow_advance", args))
    return False


def lado_bodies(text: str) -> str:
    """The bodies of LADO's messages whose lines in `text` say there is more to read, read
    with read_messages (reported as "first_read"); "" when there are none."""
    if not any(
        line.startswith("[from lado] ") and TO_READ.search(line) for line in text.splitlines()
    ):
        return ""
    read = call_tool("read_messages", {})
    report(first_read=read)
    return "\n".join(m["body"] for m in read if m["from"] == "lado" and m["body"])


ending = False  # end_session has begun


def end_session() -> None:
    """End the session once, whatever came first: SIGHUP, the end of input, or an error
    reading the terminal (a killed pty can end the read before the signal is handled)."""
    global ending
    if ending:
        return
    ending = True
    if os.environ.get("FAKE_AGENT_HANGUP_HOOK") == "1":
        time.sleep(float(os.environ.get("FAKE_AGENT_HANGUP_DELAY", "0")))
        report(hung_up=hook("session_end"))
    else:
        hook("session_end")


def hung_up(*_) -> None:
    """Its tmux window was killed: like Claude Code, it ends its session with the hook
    (FAKE_AGENT_HANGUP_HOOK), else it exits at once. When the end of its input came first,
    that session end is under way: this handler leaves it to finish."""
    if ending:
        return
    if os.environ.get("FAKE_AGENT_HANGUP_HOOK") == "1":
        end_session()
    os._exit(0)


def trusted() -> bool:
    """Whether Claude Code's config in $CLAUDE_CONFIG_DIR trusts the main root of the
    repository the agent runs in."""
    common = subprocess.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        capture_output=True,
        text=True,
    ).stdout.strip()
    root = os.path.dirname(os.path.realpath(common))
    try:
        with open(os.path.join(os.environ["CLAUDE_CONFIG_DIR"], ".claude.json")) as file:
            entry = json.load(file).get("projects", {}).get(root)
    except (OSError, ValueError, KeyError):
        return False
    return isinstance(entry, dict) and entry.get("hasTrustDialogAccepted") is True


def main() -> None:
    global turn_error, lose_output, in_background
    if os.environ.get("FAKE_AGENT_CRASH_AT_START") == "1":
        os._exit(3)
    token = os.environ.get("FAKE_AGENT_LAUNCH_TOKEN")
    if token:
        os.environ["LADO_AGENT_TOKEN"] = token  # a forged one, for its hooks and lado mcp
    elif token is not None:
        os.environ.pop("LADO_AGENT_TOKEN", None)  # as launched by an earlier LADO
    signal.signal(signal.SIGHUP, hung_up)
    print("\x1b[?2004h", end="", flush=True)  # bracketed paste mode
    report(
        prompt=config["prompt"], skills=load_skills(), mcp=config["mcp"], environ=dict(os.environ)
    )
    asks = "1" in (
        os.environ.get("FAKE_AGENT_ASKS_FIRST"),
        os.environ.get("FAKE_AGENT_ASKS_UNKNOWN"),
    )
    if asks or (os.environ.get("FAKE_AGENT_TRUST") == "1" and not trusted()):
        print("Go on? Type yes; Enter alone exits", flush=True)
        if read_input() != "yes":
            os._exit(1)
    # Like Claude Code: the MCP server connects while the session-start hook runs.
    lado_mcp.connect()
    hold = os.environ.get("FAKE_AGENT_START_HOLD")
    note = os.environ.get("FAKE_AGENT_START_NOTE")
    if hold and note:
        hook("session_start", note=note)
    while hold and not os.path.exists(hold):
        time.sleep(0.05)
    if hold and not os.environ.get("FAKE_AGENT_START_KEEPS"):
        termios.tcflush(sys.stdin, termios.TCIFLUSH)  # what was typed meanwhile is lost whole
    hook("session_start", ready=bool(hold))
    text = None
    first = True  # the next input is its first
    continued = False  # this turn goes on from what the turn-end hook printed
    while True:
        if text is None:
            text = read_input()
            if text is None:
                break
        if not text.strip():
            text = None
            continue
        print(f"> {text!r}", flush=True)
        if text == "switch":
            hook("conversation_end")
            pause()
            hook("conversation_start")
            text = None
            continue
        if text == "dialog":
            print(f"> swallowed {read_input()!r}", flush=True)
            text = None
            continue
        log_input(text)
        if not (continued and config.get("says_continued")):
            hook("prompt_submit", text)
        try:
            if first:  # its task: read it and do it
                first = False
                text = "\n".join(filter(None, [text, lado_bodies(text)]))
            if work(text):
                break
        except Exception:
            traceback.print_exc()
        turn_error = turn_error or always_error
        background, in_background = in_background, False
        if turn_error:
            # Its output goes nowhere.
            hook("turn_end", error=turn_error, output_ignored=True, background=background)
            turn_error, text, continued = "", None, False
            continue
        output = hook(
            "turn_end",
            continued=continued and config.get("says_continued", False),
            background=background,
        )
        if lose_output:
            output, lose_output = "", False
        text = output if output and config["continue_on_turn_end"] else None
        continued = text is not None
    end_session()


if __name__ == "__main__":
    main()
