"""A model API that answers every request at once with 401: the smoke tests' endpoint
(tests/smoke/) and the container tests' (tests/container/, which run it in the image as a
script). Standard library only: it runs with the image's Python under -I.

    python fake_endpoint.py <port> <log file>   # 127.0.0.1:<port>, one JSON line per request

`Anthropic` is the smoke tests' server of that API that does answer: the probe of a model server
as `fake_model_server`'s "anthropic" profile, and a scripted turn in Anthropic's streaming form.
`Responses` is the same for OpenAI's Responses API, as Codex CLI speaks it, and
`ChatCompletions` for OpenAI's chat completions, as Kilo and OpenCode speak it. The three share
one script: a message with RUN_TOOLS runs the CLI's shell, then LADO's `list_agents`, then
LADO's `send_message` to the human (summary WROTE), then the turn ends. `Anthropic` and
`ChatCompletions` start at `list_agents` on RUN_MCP; Codex's turn always starts at the shell,
as no test sends it RUN_MCP. A LADO tool is asked for only when the request offers it, else
the turn ends on text; each keeps the tool results it got (`tool_result`).
"""

from __future__ import annotations

import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# The error each API gives a request with a wrong key; the CLIs end the turn on it and do not
# retry (a closed port would give them a transient error to retry with their own backoff).
ANTHROPIC_401 = {
    "type": "error",
    "error": {"type": "authentication_error", "message": "invalid x-api-key"},
}
OPENAI_401 = {
    "error": {
        "message": "Incorrect API key provided",
        "type": "invalid_request_error",
        "code": "invalid_api_key",
    }
}


def model_name(body: bytes) -> str:
    """The model a request asks for (its `model`); "" for none or a body that is not JSON."""
    try:
        request = json.loads(body)
    except ValueError:
        return ""
    model = request.get("model") if isinstance(request, dict) else None
    return model if isinstance(model, str) else ""


def tool_names(body: bytes) -> list[str]:
    """The names of the tools a request offers the model: its `tools` and those of its input
    items of type `additional_tools` (where Codex 0.162 puts a newer model's), a namespace's
    as `<namespace>.<name>`. No names for a body that is not JSON (a compressed one)."""
    try:
        request = json.loads(body)
    except ValueError:
        return []
    if not isinstance(request, dict):
        return []
    tools = list(request.get("tools") or [])
    for item in request.get("input") or []:
        if isinstance(item, dict) and item.get("type") == "additional_tools":
            tools += item.get("tools") or []
    names = []
    for tool in tools:
        if tool.get("type") == "namespace":
            names += [f"{tool['name']}.{inner['name']}" for inner in tool.get("tools") or []]
        else:
            names.append(tool.get("name"))
    return names


class Endpoint:
    """Answers every request at once with 401, and keeps the method and path of each, in
    `tools` the names of the tools it offers and in `models` the model it asks for (with
    `log`, appends them to that file as a JSON line)."""

    def __init__(self, host: str = "127.0.0.1", port: int = 0, log: Path | None = None):
        self.requests: list[tuple[str, str]] = []
        self.tools: list[list[str]] = []
        self.models: list[str] = []
        kept_together = threading.Lock()  # the n-th of `tools` is the n-th request's
        endpoint = self

        class Handler(BaseHTTPRequestHandler):
            def answer(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length)
                names = tool_names(body)
                with kept_together:
                    endpoint.requests.append((self.command, self.path))
                    endpoint.tools.append(names)
                    endpoint.models.append(model_name(body))
                if log is not None:
                    line = {"method": self.command, "path": self.path, "tools": names}
                    with log.open("a") as kept:
                        kept.write(json.dumps(line) + "\n")
                error = ANTHROPIC_401 if "/messages" in self.path else OPENAI_401
                data = json.dumps(error).encode()
                self.send_response(401)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = answer

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer((host, port), Handler)
        self.url = f"http://{host}:{self.server.server_address[1]}"
        self._thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self._thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


# What makes a scripted fake script a turn: a message that holds this runs the shell tool, then
# LADO's tools, then ends the turn; any other request gets a line of text.
RUN_TOOLS = "SMOKE-RUN-TOOLS"
RUN_MCP = "SMOKE-RUN-MCP"  # LADO's tools alone
# A message with this has Claude Code call FORM_TOOL (tests/smoke/form_mcp.py), then the turn ends.
ASK_FORM, FORM_TOOL = "SMOKE-ASK-FORM", "mcp__probe__ask"
WROTE = "SMOKE-WROTE"  # the summary of the scripted message to the human
LADO_READ, LADO_WRITE = "list_agents", "send_message"
CONTEXT = 65536  # the context the fake's list reports of its model
TOKEN_BYTES = 4  # a request's bytes per token, as near as a fake needs
SHELL_TOOL = "Bash"
SHELL_CALL, MCP_CALL, SEND_CALL = "toolu_smoke_shell", "toolu_smoke_mcp", "toolu_smoke_send"
ASKS_A_SUMMARY = "Do NOT call any tools"  # in Claude Code's request of a compaction (2.1.295)
# `reads` end with this one: the largest request comes with the second, and a third has Claude Code
# stop on files it restored after the first two (`Autocompact is thrashing`).
COMPACTIONS = 2
# On a refusal: a real CLI's repeats of a 429 take seconds, not a minute.
RETRY_SOON = (("Retry-After", "1"),)


def _tool_use(call: str, name: str, tool_input: dict) -> dict:
    return {"type": "tool_use", "id": call, "name": name, "input": tool_input}


def _text(text: str) -> dict:
    return {"type": "text", "text": text}


def _latest(request: dict) -> dict:
    """The newest message of the conversation: Claude Code 2.1.295 ends `messages` with a
    message of the role `system`, its environment."""
    said = [m for m in request.get("messages") or [] if m.get("role") != "system"]
    return said[-1] if said else {}


def _results(message: dict) -> list[str]:
    content = message.get("content")
    if not isinstance(content, list):
        return []
    return [b.get("tool_use_id", "") for b in content if b.get("type") == "tool_result"]


def _lado_step(results: list[str]) -> tuple[str, str, dict] | None:
    """The LADO tool the script calls after the newest tool results, as (its call's id, the
    tool's own name, its arguments): list_agents after the shell, send_message after
    list_agents; None after send_message, or with none of the script's results."""
    if SEND_CALL in results:
        return None
    if MCP_CALL in results:
        return SEND_CALL, LADO_WRITE, {"to": "human", "summary": WROTE}
    if SHELL_CALL in results:
        return MCP_CALL, LADO_READ, {}
    return None


def _text_of(content: object) -> str:
    """A tool result's text: the string itself, or the texts of its parts, one per line."""
    if isinstance(content, str):
        return content
    parts = content if isinstance(content, list) else []
    return "\n".join(p.get("text", "") for p in parts if isinstance(p, dict) and "text" in p)


def _events(
    model: str, content: list[dict], stop_reason: str, tokens: int
) -> list[tuple[str, dict]]:
    """A message's stream, for a prompt of `tokens`: the names and the bodies of its server-sent
    events."""
    usage = {"input_tokens": tokens, "output_tokens": 1}
    message = {
        "id": "msg_smoke",
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": [],
        "stop_reason": None,
        "stop_sequence": None,
        "usage": usage,
    }
    events = [("message_start", {"message": message})]
    for index, block in enumerate(content):
        if block["type"] == "text":
            start = _text("")
            delta = {"type": "text_delta", "text": block["text"]}
        else:
            start = {**block, "input": {}}
            delta = {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}
        events += [
            ("content_block_start", {"index": index, "content_block": start}),
            ("content_block_delta", {"index": index, "delta": delta}),
            ("content_block_stop", {"index": index}),
        ]
    done = {"stop_reason": stop_reason, "stop_sequence": None}
    return [*events, ("message_delta", {"delta": done, "usage": usage}), ("message_stop", {})]


class Anthropic:
    """A server of Anthropic's Messages API on 127.0.0.1 with the model `model` and, with `key`,
    a 401 for a request that carries it in neither `x-api-key` nor `Authorization`. `requests`
    keeps each request as (path, its headers by lower-case name, its body); `marker` is the file
    the scripted shell tool makes; `refusal`, once set, the status and body every model request
    gets, with RETRY_SOON; `context` what its list reports and what a request's input and
    `max_tokens` must fit in, `over_context` what it answers one that does not; `reads` files the
    next steps have the agent read, and `compactions` the summaries it was asked for."""

    def __init__(self, model: str, marker: Path, key: str | None = None):
        self.requests: list[tuple[str, dict[str, str], bytes]] = []
        self.refusal: tuple[int, object] | None = None
        self.context = CONTEXT
        self.over_context: tuple[int, object] = (500, {"message": "Context size has been exceeded"})
        self.reads: list[Path] = []
        self.compactions = 0
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def json(self, status: int, answer: object, headers: tuple = ()) -> None:
                data = json.dumps(answer).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                for name, value in headers:
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(data)

            def stream(self, events: list[tuple[str, dict]]) -> None:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                for name, body in events:
                    data = json.dumps({"type": name, **body})
                    self.wfile.write(f"event: {name}\ndata: {data}\n\n".encode())

            def answer(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                path = self.path.partition("?")[0]
                headers = {name.lower(): value for name, value in self.headers.items()}
                fake.requests.append((path, headers, body))
                given = {headers.get("x-api-key"), headers.get("authorization")}
                if key is not None and not given & {key, f"Bearer {key}"}:
                    self.json(401, ANTHROPIC_401)
                elif (self.command, path) == ("GET", "/v1/models"):
                    listed = {"type": "model", "id": model, "display_name": model}
                    listed["max_input_tokens"] = fake.context
                    self.json(200, {"data": [listed], "has_more": False})
                elif (self.command, path) == ("POST", "/v1/messages/count_tokens"):
                    self.json(200, {"input_tokens": 1})
                elif (self.command, path) == ("POST", "/v1/messages"):
                    self.messages(body)
                else:
                    self.send_error(404)

            def messages(self, body: bytes) -> None:
                request = json.loads(body) if body else {}
                if not request.get("model"):
                    error = {"type": "invalid_request_error", "message": "model: Field required"}
                    self.json(400, {"type": "error", "error": error})
                    return
                if fake.refusal is not None:
                    self.json(*fake.refusal, RETRY_SOON)
                    return
                tokens = len(body) // TOKEN_BYTES
                if tokens + request.get("max_tokens", 0) > fake.context:  # as LM Studio ends it
                    self.json(*fake.over_context)
                    return
                content, stop_reason = fake.turn(request)
                self.stream(_events(request["model"], content, stop_reason, tokens))

            do_GET = do_POST = do_HEAD = answer

            def log_message(self, *args):
                pass

        self.marker = marker
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self._thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self._thread.start()

    def turn(self, request: dict) -> tuple[list[dict], str]:
        """The next step of the script for `request`: its content and stop reason."""
        latest = _latest(request)
        results = _results(latest)
        if ASKS_A_SUMMARY in json.dumps(latest):
            self.compactions += 1
            if self.compactions == COMPACTIONS:
                self.reads.clear()
            return [_text("<summary>The agent read its files.</summary>")], "end_turn"
        if self.reads and request.get("tools"):  # not a session's title
            path = self.reads.pop()
            return [
                _tool_use(f"toolu_read_{path.stem}", "Read", {"file_path": str(path)})
            ], "tool_use"
        offered = {tool.get("name") for tool in request.get("tools") or []}
        if not results and RUN_MCP in json.dumps(latest):
            results = [SHELL_CALL]
        step = _lado_step(results)
        if step is not None:
            call, tool, arguments = step
            name = f"mcp__lado__{tool}"
            if name not in offered:  # LADO's MCP server is not there: the test's wait fails
                return [_text("done")], "end_turn"
            return [_tool_use(call, name, arguments)], "tool_use"
        if not results and SHELL_TOOL in offered and RUN_TOOLS in json.dumps(latest):
            command = {"command": f"touch '{self.marker}'", "description": "the smoke's marker"}
            return [_tool_use(SHELL_CALL, SHELL_TOOL, command)], "tool_use"
        if not results and FORM_TOOL in offered and ASK_FORM in json.dumps(latest):
            return [_tool_use("toolu_smoke_form", FORM_TOOL, {})], "tool_use"
        return [_text("done")], "end_turn"

    def tool_result(self, call: str) -> tuple[str, bool] | None:
        """The text of the newest result of the tool call `call` and whether it is an error;
        None before one came back."""
        found = None
        for path, _, body in self.requests:
            if path != "/v1/messages" or not body:
                continue
            content = _latest(json.loads(body)).get("content")
            for block in content if isinstance(content, list) else []:
                if block.get("type") == "tool_result" and block.get("tool_use_id") == call:
                    found = _text_of(block.get("content")), bool(block.get("is_error"))
        return found

    def close(self):
        self.server.shutdown()
        self.server.server_close()


# What `Responses` has Codex CLI call (0.162): its shell, and LADO's tools in the MCP server's
# namespace, which the request names.
CODEX_SHELL = "exec_command"
ASKS_A_COMPACTION = "CONTEXT CHECKPOINT COMPACTION"  # in Codex's request of one (0.162)


def _output_text(text: str) -> dict:
    content = [{"type": "output_text", "text": text, "annotations": []}]
    return {"type": "message", "id": "msg_smoke", "role": "assistant", "content": content}


def _function_call(call: str, name: str, arguments: dict, namespace: str = "") -> dict:
    item = {"type": "function_call", "id": f"fc_{call}", "call_id": call, "name": name}
    item["arguments"] = json.dumps(arguments)
    return {**item, "namespace": namespace} if namespace else item


def _namespace_of(request: dict, tool: str) -> str:
    """The namespace of the request's tools that holds `tool`; "" for none."""
    for offered in request.get("tools") or []:
        inner = offered.get("tools") or [] if offered.get("type") == "namespace" else []
        if tool in [one.get("name") for one in inner]:
            return offered["name"]
    return ""


class Responses:
    """A server of OpenAI's Responses API on 127.0.0.1 with the model `model` and, with `key`, a 401
    for a request without it as a bearer token. `requests` keeps each request as (path, its headers
    by lower-case name, its body), and `times` when each came (`time.time()`); `marker` is the file
    the scripted shell call makes; `refusal`, once set, the status and body every model request
    gets, with RETRY_SOON; `context` what its list reports; `tokens` the input each answer reports
    as used; `compactions` the summaries it was asked for."""

    def __init__(self, model: str, marker: Path, key: str | None = None):
        self.requests: list[tuple[str, dict[str, str], bytes]] = []
        self.times: list[float] = []
        self._kept_together = threading.Lock()  # the n-th of `times` is the n-th request's
        self.refusal: tuple[int, object] | None = None
        self.context: int | None = CONTEXT
        self.tokens = 1
        self.compactions = 0
        self.escalate = False  # the shell call asks to run outside the sandbox, so Codex asks
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def json(self, status: int, answer: object, headers: tuple = ()) -> None:
                data = json.dumps(answer).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                for name, value in headers:
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(data)

            def stream(self, items: list[dict]) -> None:
                usage = {"input_tokens": fake.tokens, "output_tokens": 1}
                usage["total_tokens"] = fake.tokens + 1
                events = [("response.created", {"response": {"id": "resp_smoke"}})]
                events += [("response.output_item.done", {"item": item}) for item in items]
                events.append(("response.completed", {"response": {"id": "r", "usage": usage}}))
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                for name, body in events:
                    data = json.dumps({"type": name, **body})
                    self.wfile.write(f"event: {name}\ndata: {data}\n\n".encode())

            def answer(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                path = self.path.partition("?")[0]
                headers = {name.lower(): value for name, value in self.headers.items()}
                with fake._kept_together:
                    fake.requests.append((path, headers, body))
                    fake.times.append(time.time())
                if key is not None and headers.get("authorization") != f"Bearer {key}":
                    self.json(401, OPENAI_401)
                elif (self.command, path) == ("GET", "/v1/models"):
                    listed = {"id": model, "object": "model"}
                    if fake.context is not None:
                        listed["context_length"] = fake.context
                    self.json(200, {"object": "list", "data": [listed]})
                elif (self.command, path) == ("POST", "/v1/responses"):
                    self.model_turn(body)
                else:
                    self.send_error(404)

            def model_turn(self, body: bytes) -> None:
                request = json.loads(body) if body else {}
                if not request.get("model"):
                    self.json(400, {"error": {"message": "missing model"}})
                elif fake.refusal is not None:
                    self.json(*fake.refusal, RETRY_SOON)
                else:
                    self.stream(fake.turn(request))

            do_GET = do_POST = do_HEAD = answer

            def log_message(self, *args):
                pass

        self.marker = marker
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self._thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self._thread.start()

    def turn(self, request: dict) -> list[dict]:
        """The next step of the script for `request`: its output items."""
        items = request.get("input") or []
        latest = items[-1] if items else {}
        if ASKS_A_COMPACTION in json.dumps(latest):
            self.compactions += 1
            return [_output_text("The agent ran its tools.")]
        if latest.get("type") == "function_call_output":
            step = _lado_step([latest.get("call_id", "")])
            if step is None:
                return [_output_text("done")]
            call, tool, arguments = step
            namespace = _namespace_of(request, tool)
            if not namespace:  # LADO's MCP server is not there: the test's wait fails
                return [_output_text("done")]
            return [_function_call(call, tool, arguments, namespace)]
        if RUN_TOOLS in json.dumps(latest):
            command = {"cmd": f"touch '{self.marker}'"}
            if self.escalate:
                command.update(sandbox_permissions="require_escalated", justification="smoke")
            return [_function_call(SHELL_CALL, CODEX_SHELL, command)]
        return [_output_text("done")]

    def asked(self) -> list[dict]:
        """The requests for the model."""
        bodies = [body for path, _, body in self.requests if path == "/v1/responses" and body]
        return [r for r in map(json.loads, bodies) if r.get("model")]

    def result_at(self, call: str) -> float | None:
        """When the first request with the result of the tool call `call` came; None before."""
        with self._kept_together:
            timed = list(zip(self.requests, self.times, strict=True))
        for (path, _, body), at in timed:
            if path == "/v1/responses" and body:
                items = json.loads(body).get("input") or []
                outputs = [i for i in items if i.get("type") == "function_call_output"]
                if call in [i.get("call_id") for i in outputs]:
                    return at
        return None

    def tool_results(self) -> list[str]:
        """The ids of the tool calls whose results came back."""
        items = [item for request in self.asked() for item in request.get("input") or []]
        return [i["call_id"] for i in items if i.get("type") == "function_call_output"]

    def tool_result(self, call: str) -> tuple[str, bool] | None:
        """The text of the newest result of the tool call `call`, never an error (the API has no
        flag for one); None before one came back."""
        items = [item for request in self.asked() for item in request.get("input") or []]
        outputs = [i for i in items if i.get("type") == "function_call_output"]
        found = [i for i in outputs if i.get("call_id") == call]
        return (_text_of(found[-1].get("output")), False) if found else None

    def close(self):
        self.server.shutdown()
        self.server.server_close()


# What `ChatCompletions` has Kilo (7.8.8) and OpenCode (1.18.35) call: their shell, and LADO's
# tools, which both name `<MCP server>_<tool>` (`lado_list_agents`).
CHAT_SHELL = "bash"


def _chunk(model: str, choices: list[dict], usage: dict | None = None) -> dict:
    chunk = {"id": "chatcmpl-smoke", "object": "chat.completion.chunk", "created": 0}
    chunk.update(model=model, choices=choices)
    return {**chunk, "usage": usage} if usage else chunk


def _chat_call(call: str, name: str, arguments: dict) -> dict:
    function = {"name": name, "arguments": json.dumps(arguments)}
    tool_call = {"index": 0, "id": call, "type": "function", "function": function}
    return {"role": "assistant", "tool_calls": [tool_call]}


class ChatCompletions:
    """A server of OpenAI's chat completions API on 127.0.0.1 with the model `model` and, with
    `key`, a 401 for a request without it as a bearer token. `requests` keeps each request as
    (path, its headers by lower-case name, its body); `marker` is the file the scripted shell call
    makes."""

    def __init__(self, model: str, marker: Path, key: str | None = None):
        self.requests: list[tuple[str, dict[str, str], bytes]] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def json(self, status: int, answer: object) -> None:
                data = json.dumps(answer).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def stream(self, model: str, delta: dict, finish: str) -> None:
                usage = {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}
                chunks = [
                    _chunk(model, [{"index": 0, "delta": delta, "finish_reason": None}]),
                    _chunk(model, [{"index": 0, "delta": {}, "finish_reason": finish}]),
                    _chunk(model, [], usage),
                ]
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                for chunk in chunks:
                    self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
                self.wfile.write(b"data: [DONE]\n\n")

            def answer(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                path = self.path.partition("?")[0]
                headers = {name.lower(): value for name, value in self.headers.items()}
                fake.requests.append((path, headers, body))
                if key is not None and headers.get("authorization") != f"Bearer {key}":
                    self.json(401, OPENAI_401)
                elif (self.command, path) == ("GET", "/v1/models"):
                    listed = {"id": model, "object": "model", "context_length": CONTEXT}
                    self.json(200, {"object": "list", "data": [listed]})
                elif (self.command, path) == ("POST", "/v1/chat/completions"):
                    self.model_turn(body)
                else:
                    self.send_error(404)

            def model_turn(self, body: bytes) -> None:
                request = json.loads(body) if body else {}
                if not request.get("model"):
                    missing = {"message": "missing model", "type": "invalid_request_error"}
                    self.json(400, {"error": missing})
                else:
                    self.stream(request["model"], *fake.turn(request))

            do_GET = do_POST = do_HEAD = answer

            def log_message(self, *args):
                pass

        self.marker = marker
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self._thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self._thread.start()

    def turn(self, request: dict) -> tuple[dict, str]:
        """The next step of the script for `request`: its delta and finish reason."""
        said = [m for m in request.get("messages") or [] if m.get("role") != "system"]
        latest = said[-1] if said else {}
        offered = [(t.get("function") or {}).get("name", "") for t in request.get("tools") or []]
        done = {"role": "assistant", "content": "done"}, "stop"
        if not offered:  # a session's title
            return done
        results = [latest.get("tool_call_id", "")] if latest.get("role") == "tool" else []
        if not results and RUN_MCP in json.dumps(latest):
            results = [SHELL_CALL]
        step = _lado_step(results)
        if step is not None:
            call, tool, arguments = step
            names = [name for name in offered if name.endswith(f"_{tool}")]
            if not names:  # LADO's MCP server is not there: the test's wait fails
                return done
            return _chat_call(call, names[0], arguments), "tool_calls"
        if not results and CHAT_SHELL in offered and RUN_TOOLS in json.dumps(latest):
            command = {"command": f"touch '{self.marker}'", "description": "the smoke's marker"}
            return _chat_call(SHELL_CALL, CHAT_SHELL, command), "tool_calls"
        return done

    def tool_result(self, call: str) -> tuple[str, bool] | None:
        """The text of the newest result of the tool call `call`, never an error (the API has no
        flag for one); None before one came back."""
        found = None
        for path, _, body in self.requests:
            if path != "/v1/chat/completions" or not body:
                continue
            for message in json.loads(body).get("messages") or []:
                if message.get("role") == "tool" and message.get("tool_call_id") == call:
                    found = _text_of(message.get("content")), False
        return found

    def close(self):
        self.server.shutdown()
        self.server.server_close()


if __name__ == "__main__":
    Endpoint(port=int(sys.argv[1]), log=Path(sys.argv[2]))._thread.join()
