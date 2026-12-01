"""PROTOTYPE (LAD-339): latencies of the Agent API, from the agent's side.

bench.py health            one GET /v0/health; exit 1 when the API cannot be reached
bench.py all               the transport, a whole `lado hook` process, an unreachable API
bench.py inprocess         a whole `lado hook` process with the server half in it (the
                           way before the Agent API), for comparison; needs LADO_HOME
bench.py mcp               a whole `lado mcp` process: its answers to initialize and to
                           the first tools/list (LADO_SESSION, LADO_AGENT, LADO_INSTANCE
                           and the token in the environment); in-process without
                           LADO_AGENT_API
bench.py server-log <log>  the server's time per route, from agent-api.log
"""

import json
import math
import os
import re
import statistics
import subprocess
import sys
import time

from lado import agent_client, interpreter

RUNS = int(os.environ.get("PROTO_BENCH_RUNS", "20"))
SLOW_MS = 100  # server-log names each call at least this long


def health() -> float:
    began = time.monotonic()
    with agent_client.connect() as sock:
        sock.sendall(b"GET /v0/health HTTP/1.1\r\nHost: lado\r\nConnection: close\r\n\r\n")
        with sock.makefile("rb") as reader:
            code, headers = agent_client.read_head(reader)
            reader.read(int(headers.get("content-length", "0")))
    if code != 200:
        raise RuntimeError(f"health: HTTP {code}")
    return (time.monotonic() - began) * 1000


def show(name: str, ms: list[float]) -> None:
    ms = sorted(ms)
    p95 = ms[min(len(ms) - 1, math.ceil(len(ms) * 0.95) - 1)]
    print(f"  {name}: median {statistics.median(ms):.1f} ms, p95 {p95:.1f} ms, n={len(ms)}")


def hook_process(env: dict[str, str]) -> float:
    argv = interpreter.run_module(
        "lado.cli", "hook", "turn-end", "--session", "bench", "--agent", "bench", "--instance", "x"
    )
    began = time.monotonic()
    subprocess.run(argv, input=b"{}", env=env, capture_output=True, check=True)
    return (time.monotonic() - began) * 1000


def lean_hook_process(env: dict[str, str]) -> float:
    lean = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lean_hook.py")
    argv = [sys.executable, lean, "turn-end", "bench", "bench", "x"]
    began = time.monotonic()
    subprocess.run(argv, input=b"{}", env=env, capture_output=True, check=True)
    return (time.monotonic() - began) * 1000


def mcp_process() -> tuple[float, float]:
    """Milliseconds from the start of `lado mcp` to its answer to initialize, and to the
    first tools/list."""
    argv = interpreter.run_module("lado.mcp_stdio")
    began = time.monotonic()
    server = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def ask(id: int, method: str, params: dict | None = None) -> float:
        message = {"jsonrpc": "2.0", "id": id, "method": method, "params": params or {}}
        server.stdin.write(json.dumps(message).encode() + b"\n")
        server.stdin.flush()
        while True:
            line = server.stdout.readline()
            if not line:
                raise RuntimeError("lado mcp ended")
            if json.loads(line).get("id") == id:
                return (time.monotonic() - began) * 1000

    client = {"name": "bench", "version": "0"}
    init = ask(
        1, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": client}
    )
    server.stdin.write(b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
    tools = ask(2, "tools/list")
    server.stdin.close()
    server.wait(10)
    return init, tools


def main(args: list[str]) -> int:
    what = args[0]
    if what == "health":
        try:
            print(f"Agent API reached in {health():.1f} ms ({os.environ['LADO_AGENT_API']})")
        except Exception as error:
            print(f"Agent API not reached: {type(error).__name__}: {error}")
            return 1
        return 0
    if what == "all":
        print(f"  where: {os.environ['LADO_AGENT_API']}")
        show("one call, a new connection (GET /v0/health)", [health() for _ in range(RUNS * 5)])
        env = {k: v for k, v in os.environ.items() if k != agent_client.TOKEN_VARIABLE}
        show(
            "a whole `lado hook` process through the API", [hook_process(env) for _ in range(RUNS)]
        )
        show(
            "a lean hook process (lado.agent_client only)",
            [lean_hook_process(env) for _ in range(RUNS)],
        )
        down = {**env, agent_client.API_VARIABLE: "unix:/nonexistent/agent-api.sock"}
        show("a whole `lado hook` process, API unreachable", [hook_process(down) for _ in range(5)])
        return 0
    if what == "inprocess":
        env = {
            k: v
            for k, v in os.environ.items()
            if k not in (agent_client.API_VARIABLE, agent_client.TOKEN_VARIABLE)
        }
        show(
            "a whole `lado hook` process, server half in it",
            [hook_process(env) for _ in range(RUNS)],
        )
        return 0
    if what == "mcp":
        where = os.environ.get(agent_client.API_VARIABLE, "in process")
        print(f"  `lado mcp` ({where}):")
        first = mcp_process()
        print(f"    first start: initialize {first[0]:.0f} ms, tools/list {first[1]:.0f} ms")
        rest = [mcp_process() for _ in range(5)]
        show("  later starts: initialize", [r[0] for r in rest])
        show("  later starts: tools/list", [r[1] for r in rest])
        return 0
    if what == "server-log":
        by_route: dict[str, list[float]] = {}
        slow: list[str] = []
        for line in open(args[1]):
            if found := re.match(r"\S+ (/v0/\S+) 200 ([\d.]+) ms(.*)", line):
                by_route.setdefault(found[1], []).append(float(found[2]))
                if float(found[2]) >= SLOW_MS:
                    slow.append(f"{found[1]} {found[2]} ms{found[3]}")
        for route, ms in sorted(by_route.items()):
            show(route, ms)
        print(f"  calls of {SLOW_MS} ms or more: {len(slow)}")
        for line in slow:
            print(f"    {line}")
        return 0
    raise SystemExit(__doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
