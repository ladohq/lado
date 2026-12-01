#!/usr/bin/env python3
"""PROTOTYPE (LAD-339): `docker` without Docker, for MODE=fakedocker of run.sh.

Strict: it refuses any subcommand or flag outside ALLOWED, the ones checked against the
Docker CLI reference for 29.x (docs.docker.com/reference/cli/docker/), so a flag Docker
does not know fails here first. Only `run` of the prototype's image is played: the command
after the image runs on this machine the way the container would get it (only the variables
given by `-e`, the image's PATH, HOME a folder of its own, the working folder of `-w`; a
mounted Unix socket's path in LADO_AGENT_API is mapped back to the host's, the image's
`python` and /opt/lado to this clone's). Any other run (the image's maker) and the other
subcommands are checked and do nothing. What it cannot show: Docker's own file sharing,
uids, signals, the VM's clock."""

import os
import sys
import tempfile
from pathlib import Path

CLONE = Path(__file__).resolve().parents[1]
PYTHON = str(CLONE / ".venv" / "bin" / "python")
IMAGE = "lado-proto:lad-339"
# subcommand: {flag: takes a value}; the positional arguments each one takes
ALLOWED = {
    "run": {
        "--rm": False, "-i": False, "-t": False, "--init": False, "--name": True,
        "--label": True, "--add-host": True, "-v": True, "-w": True, "-e": True,
    },
    "commit": {"--change": True},
    "rm": {"-f": False},
    "ps": {"-a": False, "-q": False, "--filter": True},
    "image rm": {"-f": False},
    "image inspect": {},
    "system df": {},
}  # fmt: skip
POSITIONALS = {"commit": (2, 2), "rm": (1, 99), "ps": (0, 0), "image rm": (1, 99),
               "image inspect": (1, 99), "system df": (0, 0)}  # fmt: skip


def refuse(why: str) -> None:
    print(f"fake_docker: {why} (not in its list of flags checked for Docker 29.x)",
          file=sys.stderr)  # fmt: skip
    sys.exit(125)


def parse(args: list[str]) -> tuple[str, list[tuple[str, str | None]], list[str]]:
    """The subcommand, its flags with their values, the rest; refused when not allowed."""
    if not args:
        refuse("no subcommand")
    command = " ".join(args[:2]) if args[0] in ("image", "system") else args[0]
    if command not in ALLOWED:
        refuse(f"subcommand {command!r}")
    flags = ALLOWED[command]
    i = len(command.split())
    found = []
    while i < len(args) and args[i].startswith("-"):
        flag = args[i]
        if flag not in flags:
            refuse(f"flag {flag!r} of `docker {command}`")
        if flags[flag]:
            if i + 1 >= len(args):
                refuse(f"flag {flag!r} without its value")
            found.append((flag, args[i + 1]))
            i += 2
        else:
            found.append((flag, None))
            i += 1
    rest = args[i:]
    if command in POSITIONALS:
        low, high = POSITIONALS[command]
        if not low <= len(rest) <= high:
            refuse(f"`docker {command}` with {len(rest)} arguments")
    elif not rest:
        refuse("`docker run` without an image")
    return command, found, rest


def main(args: list[str]) -> None:
    command, flags, rest = parse(args)
    if command == "commit":
        print("sha256:" + "0" * 64)
        return
    if command == "system df":
        print("TYPE  TOTAL  ACTIVE  SIZE  RECLAIMABLE  (fake_docker: nothing)")
        return
    if command != "run" or rest[0] != IMAGE:
        return  # checked, nothing to play: ps lists nothing, inspect finds, rm removes
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin"}
    sockets: dict[str, str] = {}
    cwd = None
    for flag, value in flags:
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
    argv = rest[1:]  # after the image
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
