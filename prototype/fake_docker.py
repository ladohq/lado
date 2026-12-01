#!/usr/bin/env python3
"""PROTOTYPE (LAD-339): `docker run` without Docker, for MODE=fakedocker of run.sh.

Runs the command after the image on this machine the way the container would get it: only
the variables given by `-e`, the image's PATH, HOME a folder of its own, the working folder
of `-w`; a mounted Unix socket's path in LADO_AGENT_API is mapped back to the host's, and
the image's `python` and /opt/lado to this clone's. Mounts are otherwise the same paths, so
nothing else changes. What it cannot show: Docker's own file sharing, uids, signals, the
VM's clock."""

import os
import sys
import tempfile
from pathlib import Path

CLONE = Path(__file__).resolve().parents[1]
PYTHON = str(CLONE / ".venv" / "bin" / "python")
FLAGS_WITH_VALUE = {"--name", "--label", "--add-host", "-v", "-w", "-e"}


def main(args: list[str]) -> None:
    assert args[0] == "run", args
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin"}
    sockets: dict[str, str] = {}
    cwd = None
    i = 1
    while args[i].startswith("-"):
        flag = args[i]
        if flag in FLAGS_WITH_VALUE:
            value = args[i + 1]
            i += 2
            if flag == "-e":
                name, eq, given = value.partition("=")
                if eq:
                    env[name] = given
                elif name in os.environ:
                    env[name] = os.environ[name]
            elif flag == "-v":
                host, _, inside = value.partition(":")
                if host != inside:
                    sockets[inside] = host
            elif flag == "-w":
                cwd = value
        else:
            i += 1
    argv = args[i + 1 :]  # after the image
    api = env.get("LADO_AGENT_API", "")
    if api.startswith("unix:") and api[5:] in sockets:
        env["LADO_AGENT_API"] = "unix:" + sockets[api[5:]]
    argv = [PYTHON if a == "python" else a.replace("/opt/lado", str(CLONE)) for a in argv]
    env["HOME"] = tempfile.mkdtemp(prefix="container-home-", dir=os.environ.get("PROTO_WORK"))
    with open(Path(env["HOME"]) / ".gitconfig", "w") as config:
        config.write("[safe]\n\tdirectory = *\n")
    if cwd:
        os.chdir(cwd)
    os.execve(argv[0] if os.path.isabs(argv[0]) else PYTHON, argv, env)


if __name__ == "__main__":
    main(sys.argv[1:])
