import dataclasses
import re

import pytest

from lado import agent_client, agent_token, artifacts, state
from lado.providers import base


def _agent(name, run=None, cwd="/r"):
    return state.Agent("s", name, "worker", cwd, None, None, state.IDLE, "claude", run=run)


def _run(name, status=state.ACTIVE, at="design", visits=None):
    run = state.Run(
        session="s",
        name=name,
        flow="feature",
        snapshot='{"name": "feature"}',
        kit={"name": "k", "version": "1.0.0", "source": "project: /k"},
        task="add x",
        state=at,
        worktree="/w",
        branch="lado/s/x",
        visits=visits or {at: 1},
    )
    return dataclasses.replace(run, status=status)


@pytest.fixture
def session(lado_home, tmp_path):
    """Session "s": the supervisor in the repo, w1 a worker of run feature/x (in design, its
    second visit), w2 a worker of no run; feature/y is open too, feature/z ended."""
    state.add_session(state.Session("s", str(tmp_path), None, provider="claude"))
    state.add_agent(_agent("supervisor", cwd=str(tmp_path)))
    state.add_agent(_agent("w1", run="feature/x", cwd=str(tmp_path / "w1")))
    state.add_agent(_agent("w2", cwd=str(tmp_path / "w2")))
    state.add_run(_run("feature/x", visits={"plan": 1, "design": 2}), [])
    state.add_run(_run("feature/y", at="review"), [])
    state.add_run(_run("feature/z", status=state.ENDED), [])
    return "s"


def test_an_artifact_is_written_and_read_back_in_the_session_scope(session):
    written = artifacts.write(session, "supervisor", "plan", content="# Plan\nstep one\n")
    assert (written.full_name, written.status, written.size, written.media_type) == (
        "plan",
        "created",
        16,
        "text/markdown",
    )
    read = artifacts.read(session, "w2", "plan")
    assert read["content"] == "# Plan\nstep one\n"
    assert (read["name"], read["lines"], read["cut"]) == ("plan", 2, False)


def test_a_record_is_copied_into_another_sessions_scope_naming_its_author(session, tmp_path):
    shot = tmp_path / "w1" / "shot.png"
    shot.parent.mkdir()
    shot.write_bytes(b"\x89PNG\r\n\x1a\n" + b"x" * 30)
    written = artifacts.write(session, "w1", "shot.png", file=str(shot), title="The bug")
    artifacts.write(session, "w1", "shot.png", content="later")  # not what was attached
    state.add_session(state.Session("b", str(tmp_path), None, provider="claude"))
    copy = artifacts.copy_record(written.record, "b")
    assert (copy.full_name, copy.artifact.session, copy.artifact.title) == (
        "shot.png",
        "b",
        "The bug",
    )
    assert (copy.record.media_type, copy.record.author, copy.record.run) == (
        "image/png",
        "lado",
        None,
    )
    assert copy.record.summary == "copied from s/w1: feature/x/shot.png"
    assert artifacts.content(copy.record) == shot.read_bytes()
    _, source = artifacts.store().latest(session, "feature/x", "shot.png")
    assert artifacts.content(source) == b"later"  # the source is untouched


def test_a_bare_name_is_in_a_run_workers_run_and_in_the_session_for_the_others(session):
    artifacts.write(session, "w1", "design", content="run's")
    artifacts.write(session, "supervisor", "design", content="session's")
    assert artifacts.read(session, "w1", "design")["content"] == "run's"
    assert artifacts.read(session, "w1", "feature/x/design")["name"] == "feature/x/design"
    assert artifacts.read(session, "w2", "design")["content"] == "session's"
    assert artifacts.read(session, "supervisor", "design")["content"] == "session's"
    assert artifacts.read(session, "supervisor", "feature/x/design")["content"] == "run's"


def test_a_name_not_found_says_which_full_name_was_looked_up(session):
    artifacts.write(session, "supervisor", "plan", content="x")
    with pytest.raises(artifacts.ArtifactError, match='no artifact "feature/x/plan"'):
        artifacts.read(session, "w1", "plan")  # no fallback to the session's scope
    with pytest.raises(artifacts.ArtifactError, match='no artifact "feature/y/plan"'):
        artifacts.read(session, "supervisor", "feature/y/plan")


@pytest.mark.parametrize(
    "agent, name, allowed",
    [
        ("w1", "feature/y/design", 'only to run feature/x\'s scope: "design" or "feature/x/'),
        ("w2", "feature/x/design", "only to the session's scope"),
        ("supervisor", "feature/z/design", "run feature/z is ended"),
        ("supervisor", "feature/q/design", 'no run "feature/q"'),
    ],
)
def test_who_may_write_where_and_the_refusal_names_the_allowed_scope(session, agent, name, allowed):
    with pytest.raises(artifacts.ArtifactError, match=re.escape(allowed)):
        artifacts.write(session, agent, name, content="x")
    assert artifacts.store().list(session) == []


def test_the_supervisor_writes_to_the_session_and_any_open_run(session):
    for name in ("plan", "feature/x/plan", "feature/y/plan"):
        assert artifacts.write(session, "supervisor", name, content="x").full_name == name
    assert artifacts.write(session, "w1", "feature/x/notes", content="x").full_name == (
        "feature/x/notes"
    )


def test_a_write_in_a_runs_scope_keeps_the_run_its_state_and_the_states_visit(session):
    record = artifacts.write(session, "w1", "design", content="x").record
    assert (record.run, record.state, record.visit, record.author) == (
        "feature/x",
        "design",
        2,
        "w1",
    )
    record = artifacts.write(session, "supervisor", "feature/y/review", content="x").record
    assert (record.run, record.state, record.visit) == ("feature/y", "review", 1)
    record = artifacts.write(session, "w2", "notes", content="x").record
    assert (record.run, record.state, record.visit) == (None, None, None)


def test_a_worker_of_a_closed_run_writes_nothing(session):
    state.add_agent(_agent("w3", run="feature/z"))
    with pytest.raises(artifacts.ArtifactError, match="run feature/z is ended"):
        artifacts.write(session, "w3", "design", content="x")


def test_a_relative_file_is_read_from_the_folder_the_agent_was_started_in(
    session, tmp_path, monkeypatch
):
    (tmp_path / "w2").mkdir()
    (tmp_path / "w2" / "report.md").write_text("from w2's folder")
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "elsewhere" / "report.md").write_text("from the process's cwd")
    monkeypatch.chdir(tmp_path / "elsewhere")
    written = artifacts.write(session, "w2", "report", file="report.md")
    assert artifacts.read(session, "w2", "report")["content"] == "from w2's folder"
    assert (written.status, written.media_type) == ("created", "text/markdown")
    with pytest.raises(artifacts.ArtifactError, match="is outside your folders"):
        artifacts.write(session, "w2", "other", file=str(tmp_path / "elsewhere/report.md"))


def _refusal(given, cwd, home, temp=None, resolves=None):
    """The refusal of a file outside the agent's folders (artifacts.write)."""
    where = f" (resolves to {resolves})" if resolves else ""
    temp_part = f" or your temporary folder ({temp})" if temp else ""
    into = "your temporary folder" if temp else "the folder LADO started you in"
    return (
        f"{given}{where} is outside your folders: write_artifact takes a file only from the"
        f" folder LADO started you in ({cwd}){temp_part}, never from LADO's own folder"
        f" ({home}); copy a file from elsewhere, such as a skill's template, into {into}"
        " first"
    )


@pytest.fixture
def outside(tmp_path):
    """A file outside every agent's folder of `session`, and w2's folder."""
    (tmp_path.parent / f"{tmp_path.name}-outside").mkdir()
    secret = tmp_path.parent / f"{tmp_path.name}-outside" / "secret.txt"
    secret.write_text("not the agent's")
    (tmp_path / "w2").mkdir()
    return secret


def _refused(session, agent, file, message):
    with pytest.raises(artifacts.ArtifactError) as refused:
        artifacts.write(session, agent, "taken", file=file)
    assert str(refused.value) == message
    assert artifacts.store().list(session) == []  # nothing written


def test_an_absolute_path_outside_the_agents_folders_is_refused_with_the_rule(
    session, tmp_path, lado_home, outside
):
    _refused(session, "w2", str(outside), _refusal(outside, tmp_path / "w2", lado_home))


def test_a_way_out_by_dot_dot_is_refused_naming_where_it_resolves(
    session, tmp_path, lado_home, outside
):
    given = f"../../{outside.parent.name}/secret.txt"
    _refused(
        session,
        "w2",
        given,
        _refusal(given, tmp_path / "w2", lado_home, resolves=outside.resolve()),
    )


def test_a_link_in_the_agents_folder_that_leads_outside_is_refused(
    session, tmp_path, lado_home, outside
):
    (tmp_path / "w2" / "notes.md").symlink_to(outside)
    _refused(
        session,
        "w2",
        "notes.md",
        _refusal("notes.md", tmp_path / "w2", lado_home, resolves=outside.resolve()),
    )


def test_a_file_of_lados_folder_is_refused_even_inside_the_agents_folder(
    session, tmp_path, lado_home
):
    """The supervisor's folder (the repository) holds the fixture's LADO_HOME."""
    db = state.home() / "lado.db"
    assert db.is_file() and db.is_relative_to(tmp_path)
    _refused(session, "supervisor", str(db), _refusal(db, tmp_path, lado_home))


def test_the_agent_token_key_is_no_artifact(session, tmp_path, lado_home):
    """It signs every agent's token (lado.agent_token)."""
    token = agent_token.mint(session, "supervisor", "i1")
    key = agent_token.keys_dir() / token.split(".")[1]
    assert key.is_file() and key.is_relative_to(tmp_path)
    _refused(session, "supervisor", str(key), _refusal(key, tmp_path, lado_home))


@pytest.mark.parametrize("agent", ["supervisor", "w2"])
def test_a_file_of_a_skills_folder_is_refused_whatever_kind_of_kit_it_comes_from(
    session, tmp_path, lado_home, outside, agent
):
    cached = lado_home / "cache" / "kit" / "v1.0.0" / "skills" / "mock" / "template.html"
    cached.parent.mkdir(parents=True)
    cached.write_text("<html>")
    folder_kit = outside.parent / "kit" / "skills" / "mock" / "template.html"
    folder_kit.parent.mkdir(parents=True)
    folder_kit.write_text("<html>")
    cwd = tmp_path if agent == "supervisor" else tmp_path / "w2"
    for template in (cached, folder_kit):
        _refused(session, agent, str(template), _refusal(template, cwd, lado_home))


def test_a_file_inside_is_taken_by_a_relative_or_an_absolute_path(session, tmp_path, outside):
    (tmp_path / "w2" / "out").mkdir()
    (tmp_path / "w2" / "out" / "report.md").write_text("inside")
    assert artifacts.write(session, "w2", "a", file="out/report.md").size == 6
    assert artifacts.write(session, "w2", "b", file=str(tmp_path / "w2/out/report.md")).size == 6
    assert artifacts.write(session, "w2", "c", file="out/../out/report.md").size == 6


def test_a_file_of_the_agents_temporary_folder_is_taken_and_named_in_the_refusal(
    session, tmp_path, lado_home, outside, agents_tmp
):
    temp = base.make_temp_dir(state.get_agent(session, "w2"), {"TMPDIR": str(agents_tmp)})
    (temp / "shot.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    assert artifacts.write(session, "w2", "shot.png", file=str(temp / "shot.png")).size == 8
    with pytest.raises(artifacts.ArtifactError) as refused:
        artifacts.write(session, "w2", "taken", file=str(outside))
    assert str(refused.value) == _refusal(outside, tmp_path / "w2", lado_home, temp=temp)


# In `server` mode the agent's side reads the file (lado.agent_client.call_file) and the
# server writes the bytes it was given (artifacts.given_file), never opening the file.


def test_a_file_the_agent_s_side_read_is_written_from_its_bytes(session, tmp_path, lado_home):
    path = tmp_path / "w2" / "out" / "page.html"  # never made: the server opens no file
    given = artifacts.GivenFile(str(path), b"<p>given</p>")
    with artifacts.given_file(given):
        written = artifacts.write(session, "w2", "page", file="out/page.html")
    assert (written.size, written.media_type) == (12, "text/html")
    assert artifacts.read(session, "w2", "page")["content"] == "<p>given</p>"


def test_a_given_path_outside_is_refused_by_the_rule_without_opening_it(
    session, tmp_path, lado_home, outside
):
    gone = outside.parent / "gone.txt"  # an open would say "no file"
    with artifacts.given_file(artifacts.GivenFile(str(gone), b"x")):
        _refused(session, "w2", str(gone), _refusal(gone, tmp_path / "w2", lado_home))


def test_a_file_the_agent_s_side_refused_is_the_tool_s_error(session):
    with artifacts.given_file(artifacts.GivenFile(error="no file /x/y")):
        with pytest.raises(artifacts.ArtifactError, match="^no file /x/y$"):
            artifacts.write(session, "w2", "taken", file="/x/y")
    assert artifacts.store().list(session) == []


def test_given_bytes_over_the_limit_are_refused_with_the_limit(session, tmp_path, monkeypatch):
    monkeypatch.setattr(artifacts, "MAX_SIZE", 10)
    given = artifacts.GivenFile(str(tmp_path / "w2" / "big.bin"), b"x" * 11)
    with artifacts.given_file(given):
        with pytest.raises(artifacts.ArtifactError, match="11 bytes, the limit is 10 bytes"):
            artifacts.write(session, "w2", "big", file="big.bin")


def test_the_rule_is_one_function_of_both_sides(session, tmp_path, lado_home, outside):
    """The agent's side refuses with the words of the tool's own rule (agent_client.own_file)."""
    where = artifacts.folders(state.get_agent(session, "w2"))
    with pytest.raises(agent_client.FileRefused) as refused:
        agent_client.own_file(str(outside), where["cwd"], where["temp"], where["home"])
    assert str(refused.value) == _refusal(outside, tmp_path / "w2", lado_home)


def test_a_worker_of_a_run_takes_a_file_another_worker_of_the_run_made_in_its_worktree(
    session, tmp_path
):
    state.add_agent(_agent("w3", run="feature/x", cwd=str(tmp_path / "w1")))
    (tmp_path / "w1").mkdir()
    (tmp_path / "w1" / "plan.md").write_text("by w1")
    written = artifacts.write(session, "w3", "plan", file="plan.md")
    assert (written.full_name, written.size) == ("feature/x/plan", 5)


@pytest.mark.parametrize(
    "arguments, refusal",
    [
        ({}, "exactly one of content and file"),
        ({"content": "x", "file": "x.md"}, "exactly one of content and file"),
        ({"file": "missing.md"}, "no file"),
        ({"file": "."}, "not a regular file"),
    ],
)
def test_a_write_takes_content_or_an_existing_file(session, arguments, refusal):
    with pytest.raises(artifacts.ArtifactError, match=refusal):
        artifacts.write(session, "supervisor", "plan", **arguments)


@pytest.mark.parametrize(
    "name", ["", "Plan", "-plan", "my plan", "a" * 65, "plan/", "feature/x/.plan"]
)
def test_a_name_is_lower_case_letters_digits_dash_underscore_and_dot(session, name):
    with pytest.raises(artifacts.ArtifactError, match="a name is 1-64 characters"):
        artifacts.write(session, "supervisor", name, content="x")


def test_names_at_the_limits_are_taken(session):
    for name in ("a", "9" + "a" * 63, "mockup.v2_final-1.html"):
        assert artifacts.write(session, "supervisor", name, content="x").full_name == name


@pytest.mark.parametrize("field", ["title", "summary"])
def test_a_title_and_a_summary_are_one_line_of_at_most_200_characters(session, field):
    artifacts.write(session, "supervisor", "plan", content="x", **{field: "t" * 200})
    with pytest.raises(artifacts.ArtifactError, match=f"{field} must be one line of at most"):
        artifacts.write(session, "supervisor", "plan", content="x", **{field: "t" * 201})


@pytest.mark.parametrize("field", ["title", "summary"])
@pytest.mark.parametrize(
    ("bad", "named"),
    [
        ("two\nlines", "U+000A"),
        ("plan\N{ZERO WIDTH NO-BREAK SPACE}", "U+FEFF ZERO WIDTH NO-BREAK SPACE"),
        ("plan\N{LINE SEPARATOR}b", "U+2028 LINE SEPARATOR"),
        ("plan\N{RIGHT-TO-LEFT OVERRIDE}", "U+202E RIGHT-TO-LEFT OVERRIDE"),
    ],
)
def test_a_title_or_summary_with_a_hidden_character_is_refused(session, field, bad, named):
    reason = f"{field} must be one line of visible text: {named} is not allowed"
    with pytest.raises(artifacts.ArtifactError, match=f"^{re.escape(reason)}$"):
        artifacts.write(session, "supervisor", "plan", content="x", **{field: bad})
    assert artifacts.of_session(session) == []


def test_a_record_over_the_limit_is_refused_with_the_limit(session, tmp_path, monkeypatch):
    monkeypatch.setattr(artifacts, "MAX_SIZE", 10)
    (tmp_path / "big.bin").write_bytes(b"x" * 11)
    for arguments in ({"content": "x" * 11}, {"file": str(tmp_path / "big.bin")}):
        with pytest.raises(artifacts.ArtifactError, match="11 bytes, the limit is 10 bytes"):
            artifacts.write(session, "supervisor", "big", **arguments)
    assert artifacts.write(session, "supervisor", "big", content="x" * 10).size == 10


@pytest.mark.parametrize(
    "arguments, media_type",
    [
        ({"name": "plan", "content": "x"}, "text/markdown"),
        ({"name": "data.json", "content": "{}"}, "application/json"),
        ({"name": "data", "content": "{}", "media_type": "application/json"}, "application/json"),
        ({"name": "page", "file": "page.html"}, "text/html"),
        ({"name": "page.txt", "file": "page.html"}, "text/html"),  # the file's first
        ({"name": "logo.png", "file": "logo"}, "image/png"),  # else the name's
        ({"name": "blob", "file": "logo"}, "application/octet-stream"),
        ({"name": "mock", "file": "page.html", "media_type": "text/plain"}, "text/plain"),
    ],
)
def test_the_media_type_is_given_else_by_the_files_or_the_names_extension(
    session, tmp_path, arguments, media_type
):
    (tmp_path / "page.html").write_text("<p>hi</p>")
    (tmp_path / "logo").write_bytes(b"\x89PNG")
    assert artifacts.write(session, "supervisor", **arguments).media_type == media_type


def test_every_code_and_text_extension_reads_as_text_and_ts_is_no_video():
    for extension in ("md", "markdown", "txt", "log", "json", "yaml", "yml", "csv", "html"):
        assert artifacts.is_text(artifacts.EXTENSIONS[extension]), extension
    for extension in ("htm", "svg", "py", "ts", "tsx", "js", "sh", "toml", "xml"):
        assert artifacts.is_text(artifacts.EXTENSIONS[extension]), extension
    for extension in ("png", "jpg", "jpeg", "gif", "webp", "pdf"):
        assert not artifacts.is_text(artifacts.EXTENSIONS[extension]), extension
    assert artifacts.EXTENSIONS["ts"] == "text/typescript"
    assert not artifacts.is_text("application/octet-stream")


def test_a_media_type_given_must_be_one(session):
    with pytest.raises(artifacts.ArtifactError, match='media_type "markdown" is no media type'):
        artifacts.write(session, "supervisor", "plan", content="x", media_type="markdown")


def test_the_same_content_again_is_an_unchanged_record_and_a_title_given_stays(session):
    first = artifacts.write(session, "supervisor", "plan", content="v1", title="The plan")
    again = artifacts.write(session, "supervisor", "plan", content="v1", summary="no change")
    other = artifacts.write(session, "supervisor", "plan", content="v2")
    assert [first.status, again.status, other.status] == ["created", "unchanged", "created"]
    assert first.record.id != again.record.id and again.record.hash == first.record.hash
    assert again.artifact.title == other.artifact.title == "The plan"
    renamed = artifacts.write(session, "supervisor", "plan", content="v2", title="Plan B")
    assert renamed.status == "unchanged" and renamed.artifact.title == "Plan B"
    artifact, latest = artifacts.store().latest(session, "", "plan")
    assert latest.id == renamed.record.id and artifact.id == first.artifact.id


def test_a_long_text_is_read_cut_with_its_lines_and_by_a_line_range(session, monkeypatch):
    artifacts.write(
        session, "supervisor", "log", content="".join(f"line {n}\n" for n in range(1, 11))
    )
    monkeypatch.setattr(artifacts, "READ_LIMIT", 21)  # three lines of 7 characters
    read = artifacts.read(session, "supervisor", "log")
    assert (read["content"], read["lines"], read["from_line"], read["to_line"], read["cut"]) == (
        "line 1\nline 2\nline 3\n",
        10,
        1,
        3,
        True,
    )
    read = artifacts.read(session, "supervisor", "log", from_line=9)
    assert (read["content"], read["to_line"], read["cut"]) == ("line 9\nline 10\n", 10, False)
    read = artifacts.read(session, "supervisor", "log", from_line=2, to_line=3)
    assert (read["content"], read["cut"]) == ("line 2\nline 3\n", False)
    with pytest.raises(artifacts.ArtifactError, match="has 10 lines"):
        artifacts.read(session, "supervisor", "log", from_line=11)
    with pytest.raises(artifacts.ArtifactError, match="from_line and to_line"):
        artifacts.read(session, "supervisor", "log", from_line=3, to_line=2)


def test_a_single_line_over_the_limit_is_cut_by_characters(session, monkeypatch):
    artifacts.write(session, "supervisor", "blob.txt", content="x" * 50)
    monkeypatch.setattr(artifacts, "READ_LIMIT", 20)
    read = artifacts.read(session, "supervisor", "blob.txt")
    assert (read["content"], read["to_line"], read["cut"]) == ("x" * 20, 1, True)


def test_a_binary_artifact_gives_its_metadata_only(session, tmp_path):
    (tmp_path / "logo.png").write_bytes(b"\x89PNG\x00\x01")
    artifacts.write(session, "supervisor", "logo", file="logo.png")
    assert artifacts.read(session, "w2", "logo") == {
        "name": "logo",
        "media_type": "image/png",
        "size": 6,
        "binary": True,
        "note": "not shown: its header cannot be read as image/png",
    }
    (tmp_path / "doc.pdf").write_bytes(b"%PDF-1.7")
    artifacts.write(session, "supervisor", "doc", file="doc.pdf")
    assert artifacts.read(session, "w2", "doc") == {
        "name": "doc",
        "media_type": "application/pdf",
        "size": 8,
        "binary": True,
        "note": "cannot be read by an agent: only text and PNG, JPEG, GIF, WebP images",
    }


def test_text_that_is_not_utf8_is_read_with_replacement_characters(session, tmp_path):
    (tmp_path / "latin.txt").write_bytes(b"caf\xe9\n")
    artifacts.write(session, "supervisor", "latin", file="latin.txt")
    assert artifacts.read(session, "w2", "latin")["content"] == "caf�\n"


def test_an_artifact_of_the_session_is_found_by_its_id_and_another_sessions_is_not(session):
    written = artifacts.write(session, "w1", "design", content="v1")
    artifacts.write(session, "w1", "design", content="v2")
    artifact, record = artifacts.of_artifact(session, written.artifact.id)
    assert (artifact.full_name, record.size) == ("feature/x/design", 2)
    assert artifacts.content(record) == b"v2"
    state.add_session(state.Session("t", "/t", None, provider="claude"))
    assert artifacts.of_artifact("t", written.artifact.id) is None
    assert artifacts.of_artifact(session, "no-such-id") is None


def test_a_record_of_the_session_is_found_by_its_id_and_another_sessions_is_not(session):
    first = artifacts.write(session, "w1", "design", content="v1")
    artifacts.write(session, "w1", "design", content="v2")
    artifact, record = artifacts.of_record(session, first.record.id)
    assert (artifact.full_name, record) == ("feature/x/design", first.record)
    state.add_session(state.Session("t", "/t", None, provider="claude"))
    assert artifacts.of_record("t", first.record.id) is None
    assert artifacts.of_record(session, "no-such-id") is None
