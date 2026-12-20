"""The supervisor starts a session the human approved: from its own `lado mcp`, the fake
agent's MCP server, through real tmux, the session loop and the new supervisor's hooks."""

import json
import subprocess

import fake_provider
import pytest
from agent_helpers import fake_logs, install_kit, loops, settled, wait_for

from lado import kits, loop, runtime, state, tmux

pytestmark = pytest.mark.integration


def seen(session: str) -> dict:
    path = fake_logs(session, "supervisor") / "seen.json"
    return json.loads(path.read_text()) if path.exists() else {}


def idle(session: str) -> bool:
    agent = state.get_agent(session, "supervisor")
    return agent is not None and agent.status == state.IDLE


def inputs(session: str) -> list[str]:
    log = fake_logs(session, "supervisor") / "inputs.jsonl"
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def humans(session: str) -> list[state.Message]:
    return [m for m in state.list_messages(session) if m.sender == state.HUMAN]


def delivered(session: str) -> bool:
    found = humans(session)
    return bool(found) and all(m.state == state.DELIVERED for m in found)


# The human's first message (openspec change first-message): with the supervisor's first
# input, through the real queue, hooks and session loop.


def test_a_session_starts_with_the_humans_first_message(repo):
    runtime.start_session(str(repo), "s", None, "fake", prompt="Take LAD-19\nAsk first")
    try:
        wait_for(lambda: delivered("s"), "the human's first message delivered", "s")
        [message] = humans("s")
        assert (message.recipient, message.body) == ("supervisor", "Take LAD-19\nAsk first")
        line = (
            f"[from human] {runtime.FIRST_MESSAGE} (#{message.id}, 2 lines: call read_messages)"
            + runtime.HUMAN_REPLY_HINT
        )
        assert line in inputs("s")[0].splitlines()  # its first input
        assert not [text for text in inputs("s") if "LAD-19" in text]  # the body is not typed
    finally:
        runtime.stop_session("s")


def test_a_resumed_session_gets_the_humans_message_after_lados(repo):
    runtime.start_session(str(repo), "s", None, "fake")
    wait_for(lambda: idle("s"), "the supervisor idle", "s")
    runtime.stop_session("s")
    runtime.start_session(str(repo), "s", None, prompt="Continue")
    try:
        wait_for(lambda: delivered("s"), "the human's first message delivered", "s")
        [message] = humans("s")
        # By its summary: LADO's reminder of the human's unread text may come after it.
        resumed = next(
            m
            for m in reversed(state.list_messages("s"))
            if m.sender == state.LADO and m.summary.startswith("session resumed")
        )
        assert resumed.summary == "session resumed: 0 open runs"
        assert resumed.state == state.DELIVERED
        first = next(t for t in inputs("s") if "session resumed" in t).splitlines()
        assert first == [
            "[from lado] session resumed: 0 open runs",
            f"[from human] {runtime.FIRST_MESSAGE} (#{message.id}, 1 line: call read_messages)"
            + runtime.HUMAN_REPLY_HINT,
        ]
    finally:
        runtime.stop_session("s")


# A stopped session nobody signs (openspec change resume-needs-author): `lado start` by hand
# is refused; lado update's `lado start --wait-for-login` resumes it, says so, and LADO tells
# the supervisor through the real queue and hooks.


def test_a_stopped_session_nobody_signs_resumes_only_by_lado(repo, git_config):
    git = ["git", "-C", str(repo), "config", "--unset"]
    for key in ("user.name", "user.email"):
        subprocess.run([*git, key], check=True)
    runtime.start_session(str(repo), "s", None, "fake")  # git_config signs
    wait_for(lambda: idle("s"), "the supervisor idle", "s")
    runtime.stop_session("s")
    git_config.write_text("")

    def lado_start(*args: str) -> subprocess.CompletedProcess:
        argv = fake_provider.lado_command("start", str(repo), "--name", "s", "--no-attach", *args)
        return subprocess.run(argv, capture_output=True, text=True, check=False)

    by_hand = lado_start()
    assert by_hand.returncode == 1, by_hand.stderr
    assert f"lado: {runtime.NO_AUTHOR}" in by_hand.stderr.splitlines()
    assert state.get_session("s").stopped_at
    by_lado = lado_start("--wait-for-login")
    try:
        assert by_lado.returncode == 0, by_lado.stderr
        warning = runtime.UNSIGNED_RESUME.format(why=runtime.NO_AUTHOR)
        assert f"lado: {warning}" in by_lado.stderr.splitlines()
        told = f"[from lado] {runtime.UNSIGNED_SUMMARY}"
        wait_for(
            lambda: any(told in text for text in inputs("s")),
            "LADO's message about the author",
            "s",
        )
    finally:
        runtime.stop_session("s")


def test_a_repositorys_own_kit_is_not_read(repo, lado_home):
    kit = repo / ".lado" / "kits" / "team"
    (kit / "agents").mkdir(parents=True)
    (kit / "kit.yaml").write_text("name: team\nversion: 1.0.0\n")
    (kit / "agents" / "rev.md").write_text("---\nname: rev\ndescription: d\n---\nReview.\n")
    with pytest.raises(kits.KitError) as exc:
        runtime.start_session(str(repo), "s", None, "fake", kit_names=["team"])
    assert str(exc.value) == (
        f'kit "team" not found; looked in the installed kits in {lado_home / "lado.db"}, '
        f"{kits.BUILTIN}"
    )
    assert state.get_session("s") is None
    assert not tmux.has_session("s")


def test_an_approved_proposal_starts_an_independent_session_with_the_brief(repo):
    (repo / "brief.md").write_text("# Fix the login bug\n")
    kit = repo.parent / "kits" / "team"
    (kit / "skills" / "style").mkdir(parents=True)
    (kit / "kit.yaml").write_text("name: team\nversion: 1.0.0\n")
    (kit / "skills" / "style" / "SKILL.md").write_text("---\nname: style\ndescription: d\n---\n")
    install_kit(kit)
    runtime.start_session(
        str(repo), "a", None, "fake", kit_names=["default", "team"], without=["skill:style"]
    )
    try:
        wait_for(lambda: idle("a"), "a's supervisor idle", "a")
        choice = runtime.START_CHOICE.format(name="b")
        runtime.send_message(
            "a",
            "human",
            "supervisor",
            "artifact_write brief-b brief.md",
            None,
        )
        wait_for(lambda: "artifact_write" in seen("a"), "the brief written", "a")
        # Each command after the turn of another, and its reminder, is over: a command that
        # reaches the fake agent mid-turn is text to it (agent_helpers.settled).
        wait_for(lambda: settled("a", "supervisor"), "a's supervisor settled", "a")
        runtime.send_message(
            "a", "human", "supervisor", f"askhuman Start b? | {choice}, No --artifacts brief-b"
        )
        question = wait_for(
            lambda: next((m for m in state.list_messages("a") if m.kind == state.QUESTION), None),
            "the question",
            "a",
        )
        runtime.answer_question("a", question.id, choice, "the log is attached too")
        wait_for(lambda: settled("a", "supervisor"), "a's supervisor settled", "a")
        runtime.send_message("a", "human", "supervisor", f"start_session b {question.id}")
        wait_for(lambda: "start_session" in seen("a"), "start_session's result", "a")
        assert seen("a")["start_session"]["session"] == "b", seen("a")["start_session_text"]

        # B: its own session, the caller's repo and settings, its supervisor reads the brief.
        b = state.get_session("b")
        assert (b.repo, b.provider, b.permission_mode, b.kits, b.without) == (
            str(repo),
            "fake",
            None,
            ["default", "team"],
            ["skill:style"],
        )
        wait_for(lambda: "first_read" in seen("b"), "b's supervisor reads its first input", "b")
        [first] = seen("b")["first_read"]
        assert first["from"] == "lado"
        assert f"a/supervisor's proposal #{question.id}" in first["summary"]
        assert "the log is attached too" in first["body"]
        assert [a["name"] for a in first["artifacts"]] == ["brief-b"]
        environ = seen("b")["environ"]
        assert (environ["LADO_SESSION"], environ["LADO_AGENT"]) == ("b", "supervisor")
        assert "LADO_INSTANCE" not in environ  # not a's, from a's `lado mcp`
        lado_mcp = seen("b")["mcp"]["lado"]["env"]
        assert (lado_mcp["LADO_SESSION"], lado_mcp["LADO_INSTANCE"]) == (
            "b",
            state.get_agent("b", "supervisor").instance,
        )
        wait_for(lambda: idle("b"), "b's supervisor idle", "b")
        runtime.send_message("b", "human", "supervisor", "artifact_read brief-b")
        wait_for(lambda: "artifact_read" in seen("b"), "b reads the brief", "b")
        assert seen("b")["artifact_read"]["content"] == "# Fix the login bug\n"

        # One approval starts one session.
        wait_for(lambda: settled("a", "supervisor"), "a's supervisor settled", "a")
        runtime.send_message("a", "human", "supervisor", f"start_session b {question.id}")
        wait_for(
            lambda: "exists already" in " ".join(seen("a")["start_session_text"]),
            "the second start refused",
            "a",
        )

        # B outlives A.
        runtime.stop_session("a")
        assert tmux.has_session("b")
        assert loop.running("b")
        # Its passes: in `server` mode the server's, with no `lado loop` from a's tree.
        assert len(loops("b")) == 1
        # After its reminder of the human's last message, which it answered in no chat.
        wait_for(lambda: idle("b"), "b's supervisor idle", "b")
    finally:
        for session in ("a", "b"):
            sess = state.get_session(session)
            if sess and not sess.stopped_at:
                runtime.stop_session(session)
