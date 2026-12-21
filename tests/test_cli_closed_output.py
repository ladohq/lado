"""A `lado` command whose output's reader has closed it (`lado log s | head`) ends quietly,
as standard command-line tools do; a broken pipe that is not the output's stays an error
(lado.cli.main, LAD-394)."""

import json
import os
import subprocess
import sys

import pytest

from lado import cli, state


def _journal(home):
    path = home / "errors.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def _into_closed_pipe(*args: str) -> subprocess.CompletedProcess:
    """The real `lado <args>` with stdout on a pipe whose reader closed it before the start."""
    read, write = os.pipe()
    os.close(read)
    try:
        return subprocess.run(
            [sys.executable, "-m", "lado.cli", *args],
            stdout=write,
            stderr=subprocess.PIPE,
            text=True,
            timeout=60,
        )
    finally:
        os.close(write)


@pytest.fixture
def session(lado_home):
    state.add_session(state.Session("s", "/r", None, provider="claude"))
    for n in range(3):
        state.add_event("s", "w1", state.STATUS, f"busy {n}")
    return "s"


@pytest.mark.parametrize(
    "args",
    [("log", "s"), ("ls",), ("--version",), ("--help",), ()],
    ids=["log", "ls", "version", "help", "bare"],
)
def test_a_closed_reader_ends_the_command_quietly(session, lado_home, args):
    done = _into_closed_pipe(*args)
    assert (done.returncode, done.stderr) == (141, "")
    assert _journal(lado_home) == []


def test_a_broken_pipe_not_of_stdout_is_journaled(monkeypatch, lado_home):
    read, write = os.pipe()  # stdout: a pipe whose reader stays open
    out = os.fdopen(write, "w")

    def fail(args):
        raise BrokenPipeError(32, "Broken pipe")  # as from a pipe to a child process

    monkeypatch.setattr(cli, "cmd_ls", fail)
    monkeypatch.setattr(sys, "stdout", out)
    try:
        with pytest.raises(BrokenPipeError):
            cli.main(["ls"])
    finally:
        out.close()
        os.close(read)
    [line] = _journal(lado_home)
    assert (line["where"], line["type"]) == ("cli:ls", "BrokenPipeError")
