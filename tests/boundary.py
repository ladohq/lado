"""The boundary cell's pure part (docs/testing.md, "The boundary cell"): the canaries, the
list of what the tests' container place still lacks (KNOWN_GAPS) with the canary findings
each gap explains, and the comparison of the fake agent's probe with both. No Docker: the
cell (tests/container/test_agent_in_container.py) and its unit tests
(tests/test_boundary_findings.py) import it.

A canary is a value of SHAPE made per run, one per kind: hidden where an agent at the
container place must not see it, and a control where it must. The probe
(tests/integration/fake_agent.py, `probe`) reports a SHA-256 of every match with the kind
of place it was found in, never the value; `compare` maps the hashes back. No message here
holds a value: a path is named with `<canary>` where it held one."""

import hashlib
import re
import secrets
from collections.abc import Mapping
from typing import NamedTuple

# A value of the cell, a prefix and 128 random bits; fake_agent.py searches by the same.
SHAPE = re.compile(r"ladocanary[0-9a-f]{32}")
KINDS = ("lado_home", "other_session", "other_project", "tmux_socket")
# The kinds of place the probe searches: its own environment, the processes' command lines,
# the environments of the processes it may read, the files changed during the run.
WHERE = ("environment", "processes", "process_environments", "files")

Finding = tuple[str, str, "str | None"]  # (kind, where, a file's path or None)


class Canary(NamedTuple):
    hidden: str  # where the agent must not see it
    control: str  # where it must


class Gap(NamedTuple):
    """What the container place lacks, what ends it, and the findings of hidden canaries it
    explains (a file's by its path, a process place's without one)."""

    missing: str
    ends: str
    findings: frozenset = frozenset()


AGENT_FOLDER = "/agent/box/supervisor"  # the cell's agent's folder at the place

# What the container place lacks: each entry is a test of the state wanted there
# (tests/container/test_agent_in_container.py), and the change that closes a gap removes
# its entry, its test and its findings.
KNOWN_GAPS = {
    "hooks_log": Gap(
        "the agent's hooks write hooks.log under the host's LADO_HOME, which the container "
        "does not have, so a hook's log line is lost",
        "the agent's logs move to its own folder",
    ),
    "queue": Gap(
        "the agent's hooks keep what the server did not take in a queue under the host's "
        "LADO_HOME, which the container does not have",
        "the queue moves to the agent's folder",
    ),
    "cli_folders": Gap(
        "the CLIs' config and state folders are made under the host's LADO_HOME (the fake "
        "agent's config comes in its bundle)",
        "the CLIs' folders move to the agent's folder",
    ),
    "lado_variables": Gap(
        "the agent's environment still holds LADO's variables of this machine "
        "(LADO_HOME, LADO_TMUX_SOCKET, LADO_ENV_DIR, LADO_REPOS)",
        "the agent's environment drops LADO's variables",
        frozenset(
            {
                ("tmux_socket", "environment", None),
                ("tmux_socket", "process_environments", None),
                # The LADO MCP server's environment in the fake agent's config (env.json,
                # its launch file, is gone once the agent started).
                ("tmux_socket", "files", f"{AGENT_FOLDER}/fake.json"),
            }
        ),
    ),
    "launch_files": Gap(
        "the runtime writes the agent's launch files (env.json with its check of the host's "
        "PATH, the token's key record, commit authors, the GitHub and GitLab CLIs' configs, "
        "lead skills) into its folder under the host's LADO_HOME",
        "each of them moves to the agent's folder at its place",
    ),
    "temp_folder": Gap(
        "the agent's temporary folder is made under the host's temporary folder",
        "the agent's temporary folder moves to its place",
    ),
    "skill_links": Gap(
        "the bundle's skills are links to the host's kits' folders, which the container cannot see",
        "the agent's CLIs' folders move into its own folder, where skills are copied, not "
        "linked, for a place that cannot see the host",
    ),
    "workspace_at": Gap(
        "git_workspace.at serves this machine only, so the runtime's git of a worker's "
        "worktree or the repository's origin, got by its handle, is refused at the place",
        "git_workspace.at gives the workspace of the handle's place: only a shipped backend "
        "ends it",
    ),
    "server_restart": Gap(
        "a restart of the server gives its TCP listener a new port, which the running agent "
        "does not learn",
        "the backend hands the address out anew: only a shipped backend ends it",
    ),
}


def make_canaries() -> dict[str, Canary]:
    """New values for each kind, never used before."""
    new = lambda: f"ladocanary{secrets.token_hex(16)}"  # noqa: E731
    return {kind: Canary(new(), new()) for kind in KINDS}


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _place(where: str, path: str | None) -> str:
    return f"{where} at {SHAPE.sub('<canary>', path)}" if path else where


def compare(
    report: list[dict], canaries: Mapping[str, Canary], gaps: Mapping[str, Gap]
) -> list[str]:
    """The problems of a probe's report (`{hash, where, path}` each) against this run's
    canaries and the gaps' findings, each named by kind and place, never by value: a hidden
    canary's finding no gap explains, a gap's finding not found, a control not found in one
    of the kinds of place, a match no kind of this run made. None when the boundary holds."""
    by_hash = {digest(c.hidden): (k, "hidden") for k, c in canaries.items()}
    by_hash |= {digest(c.control): (k, "control") for k, c in canaries.items()}
    hidden: set[Finding] = set()
    controls: set[tuple[str, str]] = set()
    strangers: set[tuple[str, str | None]] = set()
    for found in report:
        where = found["where"]
        path = found.get("path") if where == "files" else None
        kind, role = by_hash.get(found["hash"], (None, None))
        if kind is None:
            strangers.add((where, path))
        elif role == "control":
            controls.add((kind, where))
        else:
            hidden.add((kind, where, path))
    listed = {f: name for name, gap in gaps.items() for f in gap.findings}
    problems = [
        f"{kind} in {_place(where, path)}: found, and no entry of KNOWN_GAPS explains it"
        for kind, where, path in sorted(hidden - set(listed), key=str)
    ]
    problems += [
        f"{kind} in {_place(where, path)}: named by the entry {listed[(kind, where, path)]} "
        "of KNOWN_GAPS, not found"
        for kind, where, path in sorted(set(listed) - hidden, key=str)
    ]
    problems += [
        f"the control of {kind} not found in {where}: the probe is broken"
        for kind in canaries
        for where in WHERE
        if (kind, where) not in controls
    ]
    problems += [
        f"a value of the canaries' shape that no kind of this run made, in {_place(*s)}"
        for s in sorted(strangers, key=str)
    ]
    return problems
