"""PROTOTYPE (LAD-339): what a running session does while `lado server`, the Agent API, is
down, and after it comes back.

Usage: outage.py <repo> <session> <server pid>   (after drive.py, by run.sh with OUTAGE=1)

1. a new session, its supervisor idle; the server is stopped (SIGTERM);
2. the human's message "send human during-outage" goes to the supervisor (typed in by this
   process, which needs no server): its hooks and its MCP call find no API;
3. the server starts again; the human's message "send human after-restart" follows.
Prints, at each point, the supervisor's status, the states of the messages to it and which
messages reached the human. Exits 0: the outcome is the finding.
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

from lado import agent_api_server, providers, runtime, state  # noqa: E402


def show(session: str, when: str) -> None:
    messages = state.list_messages(session)
    to_sup = [
        f"#{m.id} {m.summary!r} {m.state} x{m.attempts}"
        for m in messages
        if m.recipient == "supervisor" and m.sender == "human"
    ]
    to_human = [m.summary for m in messages if m.recipient == "human"]
    print(f"  {when}: supervisor {drive.status(session, 'supervisor')}")
    print(f"    to the supervisor: {to_sup}")
    print(f"    reached the human: {to_human}", flush=True)


def main(repo: str, session: str, pid: int) -> int:
    lado_proto.fake_provider.register(providers._PROVIDERS)
    providers.lado_command = lado_proto.lado_command
    print("outage:", flush=True)
    runtime.start_session(repo, session, None, "fake")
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
    print(f"OUTAGE SERVER {server.pid}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2], int(sys.argv[3])))
