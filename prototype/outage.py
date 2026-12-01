"""PROTOTYPE (LAD-339): what a running session does while `lado server`, the Agent API, is
down, and after it comes back.

Usage: outage.py <repo> <session> <server pid>   (after drive.py, by run.sh with OUTAGE=1)

0. control: the human's message "send human before-outage" must reach the human (the
   supervisor's `lado mcp` works);
1. a new session, its supervisor idle; the server is stopped (SIGTERM);
2. the human's message "send human during-outage" goes to the supervisor (typed in by this
   process, which needs no server): its hooks and its MCP call find no API;
3. the server starts again; the human's message "send human after-restart" follows.
Prints, at each point, the supervisor's status, the states of the messages to it and which
messages reached the human; at the end, the verdict: what reached the human and, from the
supervisor's pane, why a `send human` failed (the fake agent prints the tool call's error).
Exits 0 when the control message reached the human (the outcome after it is the finding),
1 when it did not (then the check itself is wrong).
"""

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import drive  # noqa: E402
import lado_proto  # noqa: E402

from lado import agent_api_server, providers, runtime, state, tmux  # noqa: E402

# A tool call on an ended `lado mcp`: the fake agent's McpError, or its write to the
# process's stdin failing.
MCP_GONE = "the LADO MCP server ended before it answered"


def show(session: str, when: str) -> None:
    messages = state.list_messages(session)
    now = time.time()
    to_sup = [
        f"#{m.id} {m.summary!r} {m.state} x{m.attempts}"
        + (f" (typed {now - m.sent_at:.1f} s ago)" if m.sent_at else "")
        for m in messages
        if m.recipient == "supervisor" and m.sender == "human"
    ]
    me = state.get_agent(session, "supervisor")
    to_human = [m.summary for m in messages if m.recipient == "human"]
    print(f"  {when}: supervisor {drive.status(session, 'supervisor')}")
    if me and me.seen_at:  # the sweep types a message again when no hook ran since (_plan)
        print(f"    its last hook: {now - me.seen_at:.1f} s ago")
    print(f"    to the supervisor: {to_sup}")
    print(f"    reached the human: {to_human}", flush=True)


def reached(session: str, text: str) -> bool:
    return any(m.recipient == "human" and text in m.summary for m in state.list_messages(session))


def wait_for(check, timeout: float) -> bool:
    began = time.monotonic()
    while not check():
        if time.monotonic() - began > timeout:
            return False
        time.sleep(0.05)
    return True


def main(repo: str, session: str, pid: int) -> int:
    lado_proto.fake_provider.register(providers._PROVIDERS)
    providers.lado_command = lado_proto.lado_command
    print("outage:", flush=True)
    runtime.start_session(repo, session, None, "fake")
    drive.wait("the supervisor idle", lambda: drive.status(session, "supervisor") == state.IDLE)
    runtime.send_message(session, "human", "supervisor", "send human before-outage")
    if not wait_for(lambda: reached(session, "before-outage"), 15):
        show(session, "control")
        print("FAILED: the control message did not reach the human: the check is wrong")
        return 1
    show(session, "control, before the outage")
    drive.wait("the supervisor idle", lambda: drive.status(session, "supervisor") == state.IDLE)
    os.kill(pid, signal.SIGTERM)
    drive.wait("the server's end", lambda: not agent_api_server.socket_path().exists(), 15)
    print("  the server is stopped", flush=True)
    t = time.monotonic()
    runtime.send_message(session, "human", "supervisor", "send human during-outage")
    time.sleep(8)  # the loop's retries (LADO_RETRY_DELAYS) and the hooks' failures meanwhile
    show(session, f"{time.monotonic() - t:.0f} s into the outage")
    server = subprocess.Popen(
        [*lado_proto.lado_command("server", "--port", "0")],
        stdout=open(state.home().parent / "server-2.log", "w"),
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    drive.wait("the server again", lambda: agent_api_server.socket_path().exists(), 15)
    print(f"  the server is back (pid {server.pid})", flush=True)
    time.sleep(5)
    show(session, "5 s after the restart")
    runtime.send_message(session, "human", "supervisor", "send human after-restart")
    time.sleep(8)
    show(session, "8 s after a new message")
    pane = tmux.run("capture-pane", "-p", "-J", "-S", "-", "-t", f"={session}:=supervisor")
    errors = [line.strip() for line in pane.splitlines() if "Error" in line]
    lost = [t for t in ("during-outage", "after-restart") if not reached(session, t)]
    print("  verdict: the control reached the human;", flush=True)
    if lost:
        print(f"    FINDING: not reached after the outage: {lost}")
        gone = [line for line in errors if MCP_GONE in line or "BrokenPipeError" in line]
        print(f"    the supervisor's pane: {len(gone)} tool call(s) failed on an ended `lado mcp`")
        print("    (its `lado mcp` lost its stream with the server and is not started again)")
        print(f"    the pane's error lines: {errors[-4:]}")
    else:
        print("    every message reached the human")
    print(f"OUTAGE SERVER {server.pid}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2], int(sys.argv[3])))
