"""tests/fake_endpoint.py: the 401 model API of the smoke and container tests, in process and
as a script (the container tests run it inside the image)."""

import json
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import fake_endpoint
import fake_endpoint as endpoints
import pytest

from lado import model_servers
from lado.providers import base

SCRIPT = Path(fake_endpoint.__file__)


def post(url: str, body: dict | None = None) -> tuple[int, dict]:
    request = urllib.request.Request(url, data=json.dumps(body or {}).encode(), method="POST")
    try:
        urllib.request.urlopen(request, timeout=5)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())
    raise AssertionError("the endpoint answered 2xx")


def test_in_process_it_answers_401_with_each_apis_body_and_keeps_requests():
    endpoint = fake_endpoint.Endpoint()
    try:
        assert post(f"{endpoint.url}/v1/messages") == (401, fake_endpoint.ANTHROPIC_401)
        assert post(f"{endpoint.url}/v1/responses") == (401, fake_endpoint.OPENAI_401)
        assert endpoint.requests == [("POST", "/v1/messages"), ("POST", "/v1/responses")]
        assert endpoint.tools == [[], []]
    finally:
        endpoint.close()


# A request as Codex 0.162 sends one to a newer model: tools at the top and, for the model's
# metadata, in an input item of type additional_tools, some in namespaces.
CODEX_REQUEST = {
    "model": "gpt-5.6-sol",
    "tools": [{"type": "function", "name": "exec_command"}],
    "input": [
        {"type": "message", "role": "user", "content": []},
        {
            "type": "additional_tools",
            "tools": [
                {"type": "namespace", "name": "functions", "tools": [{"name": "exec"}]},
                {"type": "namespace", "name": "collaboration", "tools": [{"name": "wait_agent"}]},
                {"type": "function", "name": "update_plan"},
            ],
        },
    ],
}


def test_it_keeps_the_tool_names_of_each_request():
    endpoint = fake_endpoint.Endpoint()
    try:
        post(f"{endpoint.url}/v1/responses", CODEX_REQUEST)
        request = urllib.request.Request(f"{endpoint.url}/v1/responses", data=b"\x28\xb5")
        try:
            urllib.request.urlopen(request, timeout=5)
        except urllib.error.HTTPError:
            pass
        assert endpoint.tools == [
            ["exec_command", "functions.exec", "collaboration.wait_agent", "update_plan"],
            [],  # a body that is not JSON (a compressed one) has none
        ]
        assert endpoint.models == ["gpt-5.6-sol", ""]
    finally:
        endpoint.close()


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_as_a_script_it_serves_on_its_port_and_logs_each_request(tmp_path):
    port, log = free_port(), tmp_path / "requests.jsonl"
    script = subprocess.Popen([sys.executable, "-I", str(SCRIPT), str(port), str(log)])
    try:
        deadline = time.monotonic() + 10
        while True:
            try:
                code, _ = post(f"http://127.0.0.1:{port}/v1/messages", CODEX_REQUEST)
                break
            except urllib.error.URLError:
                assert time.monotonic() < deadline, "the script never listened"
                time.sleep(0.1)
        assert code == 401
        assert json.loads(log.read_text().splitlines()[0]) == {
            "method": "POST",
            "path": "/v1/messages",
            "tools": ["exec_command", "functions.exec", "collaboration.wait_agent", "update_plan"],
        }
    finally:
        script.terminate()
        script.wait(timeout=10)


# The Responses API.


def _post(server, body, key="k"):
    request = urllib.request.Request(
        f"{server.url}/v1/responses",
        json.dumps(body).encode(),
        {"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    return urllib.request.urlopen(request, timeout=5).read().decode()


def _items(stream):
    events = [json.loads(line[6:]) for line in stream.splitlines() if line.startswith("data: ")]
    assert events[0]["type"] == "response.created"
    assert events[-1]["type"] == "response.completed"
    return [e["item"] for e in events if e["type"] == "response.output_item.done"], events[-1]


@pytest.fixture
def responses(tmp_path):
    server = endpoints.Responses("m1", tmp_path / "ran", "k")
    yield server
    server.close()


def _said(text):
    return {"type": "message", "role": "user", "content": [{"type": "input_text", "text": text}]}


def test_the_probe_sees_the_responses_api_and_the_context(responses):
    found = model_servers.probe(responses.url, "k")
    assert base.RESPONSES in found.apis and found.models == ("m1",)
    limits = model_servers.context_limits(responses.url, "k")
    assert limits["m1"].context == endpoints.CONTEXT


def test_the_script_runs_the_shell_then_lado_s_tool_then_ends(responses):
    tools = [{"type": "namespace", "name": "mcp__lado", "tools": [{"name": "list_agents"}]}]
    first = {"model": "m1", "tools": tools, "input": [_said(endpoints.RUN_TOOLS)]}
    [shell], _ = _items(_post(responses, first))
    assert (shell["name"], shell["call_id"]) == (endpoints.CODEX_SHELL, endpoints.SHELL_CALL)
    assert str(responses.marker) in json.loads(shell["arguments"])["cmd"]
    done = {"type": "function_call_output", "call_id": endpoints.SHELL_CALL, "output": "ok"}
    [mcp], _ = _items(_post(responses, {**first, "input": [done]}))
    assert (mcp["name"], mcp["namespace"]) == ("list_agents", "mcp__lado")
    last = {**done, "call_id": endpoints.MCP_CALL}
    [text], _ = _items(_post(responses, {**first, "input": [last]}))
    assert text["type"] == "message"
    assert responses.tool_results() == [endpoints.SHELL_CALL, endpoints.MCP_CALL]


def test_a_compaction_is_counted_and_usage_reported(responses):
    responses.tokens = 60000
    asks = {"model": "m1", "input": [_said(endpoints.ASKS_A_COMPACTION)]}
    _, completed = _items(_post(responses, asks))
    assert completed["response"]["usage"]["input_tokens"] == 60000
    assert responses.compactions == 1


def test_a_refusal_and_a_wrong_key(responses):
    with pytest.raises(urllib.error.HTTPError) as wrong:
        _post(responses, {"model": "m1"}, key="other")
    assert wrong.value.code == 401
    responses.refusal = (429, {"error": {"message": "slow"}})
    with pytest.raises(urllib.error.HTTPError) as limited:
        _post(responses, {"model": "m1"})
    assert (limited.value.code, limited.value.headers["Retry-After"]) == (429, "1")


def test_the_responses_script_writes_after_it_reads(responses):
    tools = [
        {
            "type": "namespace",
            "name": "mcp__lado",
            "tools": [{"name": "list_agents"}, {"name": "send_message"}],
        }
    ]
    first = {"model": "m1", "tools": tools, "input": [_said(endpoints.RUN_TOOLS)]}
    read = {"type": "function_call_output", "call_id": endpoints.MCP_CALL, "output": "[]"}
    [send], _ = _items(_post(responses, {**first, "input": [read]}))
    assert (send["name"], send["namespace"]) == ("send_message", "mcp__lado")
    assert json.loads(send["arguments"]) == {"to": "human", "summary": endpoints.WROTE}
    output = [{"type": "input_text", "text": "ok"}]
    sent = {**read, "call_id": endpoints.SEND_CALL, "output": output}
    [text], _ = _items(_post(responses, {**first, "input": [sent]}))
    assert text["type"] == "message"
    assert responses.tool_result(endpoints.MCP_CALL) == ("[]", False)
    assert responses.tool_result(endpoints.SEND_CALL) == ("ok", False)
    assert responses.tool_result("no-such-call") is None


def test_the_responses_script_asks_no_tool_it_was_not_offered(responses):
    first = {"model": "m1", "tools": [], "input": [_said(endpoints.RUN_TOOLS)]}
    done = {"type": "function_call_output", "call_id": endpoints.SHELL_CALL, "output": "ok"}
    [text], _ = _items(_post(responses, {**first, "input": [done]}))
    assert text["type"] == "message"


# Anthropic's Messages API.


@pytest.fixture
def anthropic(tmp_path):
    server = endpoints.Anthropic("m1", tmp_path / "ran", "k")
    yield server
    server.close()


def _messages(server, body):
    """The content blocks the server streams for `body`."""
    request = urllib.request.Request(
        f"{server.url}/v1/messages",
        json.dumps(body).encode(),
        {"x-api-key": "k", "Content-Type": "application/json"},
    )
    stream = urllib.request.urlopen(request, timeout=5).read().decode()
    events = [json.loads(line[6:]) for line in stream.splitlines() if line.startswith("data: ")]
    return [e["content_block"] for e in events if e["type"] == "content_block_start"]


def _results_of(*blocks):
    return {"role": "user", "content": list(blocks)}


READ, WRITE = "mcp__lado__list_agents", "mcp__lado__send_message"


def test_the_anthropic_script_asks_lado_s_tools_only_when_offered(anthropic):
    ran = {"type": "tool_result", "tool_use_id": endpoints.SHELL_CALL, "content": "ok"}
    bare = {"model": "m1", "max_tokens": 10, "tools": [{"name": "Bash"}]}
    bare["messages"] = [_results_of(ran)]
    assert [b["type"] for b in _messages(anthropic, bare)] == ["text"]
    offered = [{"name": "Bash"}, {"name": READ}, {"name": WRITE}]
    [call] = _messages(anthropic, {**bare, "tools": offered})
    assert (call["name"], call["id"]) == (READ, endpoints.MCP_CALL)
    result = {"type": "tool_result", "tool_use_id": endpoints.MCP_CALL, "is_error": True}
    result["content"] = [{"type": "text", "text": "No such"}, {"type": "text", "text": "tool"}]
    [send] = _messages(anthropic, {**bare, "tools": offered, "messages": [_results_of(result)]})
    assert (send["name"], send["id"]) == (WRITE, endpoints.SEND_CALL)
    sent = {"type": "tool_result", "tool_use_id": endpoints.SEND_CALL, "content": "sent"}
    [text] = _messages(anthropic, {**bare, "tools": offered, "messages": [_results_of(sent)]})
    assert text["type"] == "text"
    assert anthropic.tool_result(endpoints.MCP_CALL) == ("No such\ntool", True)
    assert anthropic.tool_result(endpoints.SEND_CALL) == ("sent", False)
    assert anthropic.tool_result("no-such-call") is None


def test_the_anthropic_script_reads_and_writes_alone_on_run_mcp(anthropic):
    asks = {"model": "m1", "max_tokens": 10, "tools": [{"name": READ}, {"name": WRITE}]}
    asks["messages"] = [{"role": "user", "content": endpoints.RUN_MCP}]
    [call] = _messages(anthropic, asks)
    assert call["name"] == READ


# OpenAI's chat completions.


@pytest.fixture
def chat(tmp_path):
    server = endpoints.ChatCompletions("m1", tmp_path / "ran", "k")
    yield server
    server.close()


def _chat(server, body, key="k"):
    """The deltas the server streams for `body`, and the turn's finish reason."""
    request = urllib.request.Request(
        f"{server.url}/v1/chat/completions",
        json.dumps({"stream": True, **body}).encode(),
        {"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    stream = urllib.request.urlopen(request, timeout=5).read().decode()
    lines = [line[6:] for line in stream.splitlines() if line.startswith("data: ")]
    assert lines[-1] == "[DONE]"
    chunks = [json.loads(line) for line in lines[:-1]]
    assert all(c["object"] == "chat.completion.chunk" for c in chunks)
    assert not chunks[-1]["choices"] and chunks[-1]["usage"]
    choices = [c["choices"][0] for c in chunks if c["choices"]]
    return [c["delta"] for c in choices], choices[-1]["finish_reason"]


def _calls(deltas):
    return [call for d in deltas for call in d.get("tool_calls") or []]


def _function(name):
    return {"type": "function", "function": {"name": name, "parameters": {}}}


CHAT_TOOLS = [_function("bash"), _function("lado_list_agents"), _function("lado_send_message")]


def test_the_probe_sees_chat_completions(chat):
    found = model_servers.probe(chat.url, "k")
    assert base.CHAT_COMPLETIONS in found.apis and found.models == ("m1",)


def test_the_chat_script_runs_the_shell_then_reads_then_writes(chat):
    said = {"role": "user", "content": [{"type": "text", "text": endpoints.RUN_TOOLS}]}
    first = {"model": "m1", "tools": CHAT_TOOLS, "messages": [said]}
    deltas, finish = _chat(chat, first)
    [shell] = _calls(deltas)
    assert (shell["id"], shell["function"]["name"], finish) == (
        endpoints.SHELL_CALL,
        endpoints.CHAT_SHELL,
        "tool_calls",
    )
    assert str(chat.marker) in json.loads(shell["function"]["arguments"])["command"]
    ran = {"role": "tool", "tool_call_id": endpoints.SHELL_CALL, "content": ""}
    [read] = _calls(_chat(chat, {**first, "messages": [said, ran]})[0])
    assert (read["id"], read["function"]["name"]) == (endpoints.MCP_CALL, "lado_list_agents")
    answer = {"role": "tool", "tool_call_id": endpoints.MCP_CALL}
    answer["content"] = [{"type": "text", "text": "[]"}]
    [send] = _calls(_chat(chat, {**first, "messages": [said, ran, answer]})[0])
    assert (send["id"], send["function"]["name"]) == (endpoints.SEND_CALL, "lado_send_message")
    arguments = json.loads(send["function"]["arguments"])
    assert arguments == {"to": "human", "summary": endpoints.WROTE}
    sent = {"role": "tool", "tool_call_id": endpoints.SEND_CALL, "content": "sent"}
    deltas, finish = _chat(chat, {**first, "messages": [said, ran, answer, sent]})
    assert (deltas[0]["content"], finish) == ("done", "stop")
    assert chat.tool_result(endpoints.MCP_CALL) == ("[]", False)
    assert chat.tool_result(endpoints.SEND_CALL) == ("sent", False)
    assert chat.tool_result("no-such-call") is None


def test_the_chat_script_starts_at_lado_s_tools_on_run_mcp(chat):
    said = {"role": "user", "content": endpoints.RUN_MCP}
    [read] = _calls(_chat(chat, {"model": "m1", "tools": CHAT_TOOLS, "messages": [said]})[0])
    assert read["function"]["name"] == "lado_list_agents"


def test_the_chat_script_answers_text_with_no_tools_or_no_lado_tool(chat):
    said = {"role": "user", "content": endpoints.RUN_TOOLS}
    deltas, finish = _chat(chat, {"model": "m1", "messages": [said]})  # a title
    assert (deltas[0]["content"], finish) == ("done", "stop")
    ran = {"role": "tool", "tool_call_id": endpoints.SHELL_CALL, "content": ""}
    bare = {"model": "m1", "tools": [_function("bash")], "messages": [said, ran]}
    deltas, finish = _chat(chat, bare)
    assert (_calls(deltas), finish) == ([], "stop")


def test_the_chat_fake_refuses_a_wrong_key_and_a_body_with_no_model(chat):
    for body, key, code in (({"model": "m1"}, "other", 401), ({}, "k", 400)):
        with pytest.raises(urllib.error.HTTPError) as refused:
            _chat(chat, body, key)
        assert refused.value.code == code
