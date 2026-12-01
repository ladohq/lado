"""PROTOTYPE (LAD-339): the scenario, from a session's start to the worker's commit merged.

Usage: drive.py <repo> <session>   (LADO_HOME, LADO_TMUX_SOCKET set by run.sh)

1. start the session (the supervisor, a fake agent) and wait for it to be idle;
2. the human asks the supervisor to spawn a worker whose task is to commit a file and report
   back with send_message;
3. wait for the worker's report in the supervisor's input;
4. the human asks the supervisor to merge the worker's branch and finish the worker;
5. check the commit is on main and the worker is gone.

Prints each step's time and a JSON line of them at the end; exits 1 on a step that fails.
"""

import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import lado_proto  # noqa: E402

from lado import providers, runtime, state  # noqa: E402

TIMEOUT = float(__import__("os").environ.get("PROTO_STEP_TIMEOUT", "120"))
TASK = (
    "sh echo made-by-the-worker > proto.txt && git add proto.txt"
    " && git commit -q -m 'Worker commit of the prototype'\n"
    "send supervisor committed"
)


def wait(what: str, check, timeout: float = TIMEOUT):
    began = time.monotonic()
    while True:
        result = check()
        if result:
            return result
        if time.monotonic() - began > timeout:
            raise SystemExit(f"FAILED: {what} not within {timeout:g}s")
        time.sleep(0.02)


def inputs(session: str, agent: str) -> list:
    log = state.home() / "fake-agents" / session / agent / "inputs.jsonl"
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def status(session: str, agent: str) -> str | None:
    found = state.get_agent(session, agent)
    return found.status if found else None


def has_input(session: str, agent: str, text: str, after: int = 0) -> bool:
    return any(isinstance(i, str) and text in i for i in inputs(session, agent)[after:])


def main(repo: str, session: str) -> int:
    lado_proto.fake_provider.register(providers._PROVIDERS)
    providers.lado_command = lado_proto.lado_command
    times: dict[str, float] = {}

    def step(name: str, began: float) -> None:
        times[name] = round(time.monotonic() - began, 3)
        print(f"  {name}: {times[name]:.3f} s", flush=True)

    print("scenario:", flush=True)
    t = time.monotonic()
    runtime.start_session(repo, session, None, "fake")
    step("start_session returned", t)
    wait("the supervisor idle", lambda: status(session, "supervisor") == state.IDLE)
    step("supervisor idle (first hooks and MCP over the API)", t)

    t = time.monotonic()
    before = len(inputs(session, "supervisor"))
    runtime.send_message(session, "human", "supervisor", "spawn " + TASK.replace("\n", "\\n"))
    wait("the worker's row", lambda: state.get_agent(session, "worker"))
    step("spawn_worker: the worker exists", t)
    wait("the worker idle", lambda: status(session, "worker") == state.IDLE)
    step("worker idle", t)
    wait(
        "the worker's report",
        lambda: has_input(session, "supervisor", "[from worker] committed", before),
    )
    step("worker's report in the supervisor's input", t)

    worker = state.get_agent(session, "worker")
    wait("the supervisor idle", lambda: status(session, "supervisor") == state.IDLE)
    t = time.monotonic()
    before = len(inputs(session, "supervisor"))
    runtime.send_message(
        session, "human", "supervisor", f"sh git merge -q --ff-only {worker.branch}"
    )
    wait("the merge", lambda: "Worker commit" in runtime.git(repo, "log", "--format=%s", "-1"))
    step("supervisor merged the worker's branch", t)
    wait("the supervisor idle", lambda: status(session, "supervisor") == state.IDLE)

    t = time.monotonic()
    runtime.send_message(session, "human", "supervisor", "finish worker")
    wait("the worker finished", lambda: state.get_agent(session, "worker") is None)
    step("finish_worker: the worker is gone", t)

    assert (Path(repo) / "proto.txt").read_text() == "made-by-the-worker\n"
    print("  the worker's commit is on main:", runtime.git(repo, "log", "--oneline", "-1"))
    print("TIMES " + json.dumps(times), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))
