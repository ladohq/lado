"""An MCP server for the smoke (test_hook_waits.py) whose one tool, `ask`, asks the human to fill
in a form: it answers a call of it with an elicitation request to the client, and the call
with the form's answer once one comes. Standard library only, run with `-I`."""

import json
import sys

FORM = "SMOKE-FORM: fill in a name"  # what the form says, as the CLI shows it


def send(message: dict) -> None:
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
    sys.stdout.flush()


call = None  # the id of the call of `ask` that waits for the form
for line in sys.stdin:
    message = json.loads(line)
    method, number = message.get("method"), message.get("id")
    if method == "initialize":
        info = {"name": "probe", "version": "1.0.0"}
        result = {"protocolVersion": message["params"]["protocolVersion"], "serverInfo": info}
        send({"id": number, "result": {**result, "capabilities": {"tools": {}}}})
    elif method == "tools/list":
        empty = {"type": "object", "properties": {}}
        tool = {"name": "ask", "description": "Asks the human for a name", "inputSchema": empty}
        send({"id": number, "result": {"tools": [tool]}})
    elif method == "tools/call":
        call = number
        name = {"type": "object", "properties": {"name": {"type": "string"}}}
        send(
            {
                "id": "form",
                "method": "elicitation/create",
                "params": {"message": FORM, "requestedSchema": {**name, "required": ["name"]}},
            }
        )
    elif number == "form" and call is not None:
        text = json.dumps(message.get("result") or message.get("error"))
        send({"id": call, "result": {"content": [{"type": "text", "text": text}]}})
    elif method is not None and number is not None:
        send({"id": number, "result": {}})
