"""Launch and session control in a browser: a session started from the New session window,
a refused folder, the session list row's menu, Stop from the session's head, Resume and
Forget, Forget stopped sessions from the Stopped band and Stop and forget. The server is
`lado` with the fake providers, so what it starts runs the fake agent."""

import os
import re
import subprocess
import uuid
from collections.abc import Callable

import agent_helpers
import pytest
from launch_window import (
    add_kit,
    agent,
    name_field,
    new_session,
    other_folder,
    pick_place,
    start_button,
)
from playwright.sync_api import Locator, Page, expect
from test_layout import BUILD

from lado import git_workspace, loop, runs, runtime, state
from lado import projects as lado_projects

pytestmark = pytest.mark.ui


def log_in(page: Page, server, path: str = "/sessions") -> None:
    page.goto(f"{server['url']}{path}?token={server['token']}")


def idle(session: str) -> None:
    def ready():
        agent = state.get_agent(session, "supervisor")
        return agent is not None and agent.status == state.IDLE

    agent_helpers.wait_for(ready, "the supervisor idle", session)


def running_session(repo) -> str:
    session = f"ui-{uuid.uuid4().hex[:6]}"
    runtime.start_session(str(repo), session, None, "fake")
    idle(session)
    agent_helpers.wait_for(lambda: loop.running(session), "the session loop", session)
    return session


def stopped_session(repo) -> str:
    session = running_session(repo)
    runtime.stop_session(session)
    return session


@pytest.fixture
def repos(tmp_path, monkeypatch):
    """A workspace of two repositories as LADO_REPOS; a test takes it before
    `server`, so the server's process has it."""
    folder = tmp_path / "repos"
    agent_helpers.init_repo(folder / "api")
    agent_helpers.init_repo(folder / "app")
    monkeypatch.setenv("LADO_REPOS", str(folder))
    return folder


def test_where_starts_in_the_repositories_folder(page: Page, repos, server, shot):
    log_in(page, server)
    dialog, where = other_folder(page)  # no sessions: New empty folder
    expect(where).to_have_value("")
    expect(where).to_have_attribute("placeholder", f"{repos}/…")
    folders = dialog.get_by_role("listbox", name="Folders")
    expect(folders.get_by_role("option")).to_have_text(["api/", "app/"])  # focused at the pick
    shot(page, "list")
    folders.get_by_role("option", name="app/").click()
    expect(where).to_have_value(f"{repos}/app")
    expect(dialog).to_contain_text("✓ Ready · branch main")

    pick_place(dialog, "Clone from URL…")
    url = dialog.get_by_role("textbox", name="Repository URL")
    url.fill("https://example.invalid/acme/site.git")
    # Clone into follows /api/clone-target, which needs no network; the branch listing fails.
    expect(dialog.get_by_role("textbox", name="Clone into")).to_have_value(f"{repos}/site")
    shot(page, "clone")


def test_where_without_lado_repos_starts_in_home_workspace_once_it_exists(
    page: Page, home_server, tmp_path, shot
):
    """No LADO_REPOS: the workspace is ~/workspace; the window suggests nothing in it
    until it exists (openspec change projects-in-core, D12)."""
    workspace = tmp_path / "home" / "workspace"
    log_in(page, home_server)
    dialog, where = other_folder(page)
    expect(where).to_have_attribute("placeholder", f"{workspace}/…")
    where.focus()
    page.wait_for_timeout(300)  # past the list's debounce: still nothing to suggest
    expect(dialog.get_by_role("listbox", name="Folders")).to_have_count(0)
    shot(page, "not-made")
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()

    agent_helpers.init_repo(workspace / "app")
    page.get_by_role("navigation", name="Sections").get_by_role(
        "button", name="New session"
    ).click()
    where.blur()
    where.focus()  # the draft kept Other folder…
    folders = dialog.get_by_role("listbox", name="Folders")
    expect(folders.get_by_role("option")).to_have_text(["app/"])
    shot(page, "made")


OUTSIDE = "⚠ Outside the workspace ({}): this folder is only in the container"

# A note under a field without a level: a hint, quiet text without a ground.
HINT = ".field-note:not(.ok):not(.warn):not(.bad)"


def look(note) -> dict:
    """A note's computed ground, stripe and text size."""
    return note.evaluate(
        "el => { const s = getComputedStyle(el); return {ground: s.backgroundColor,"
        " stripe: s.borderLeftColor, stripeWidth: s.borderLeftWidth, size: s.fontSize}; }"
    )


def both_themes(page: Page, shot, name: str) -> None:
    """Screenshots of the page in the light and in the dark theme."""
    for scheme in ("light", "dark"):
        page.emulate_media(color_scheme=scheme)
        shot(page, f"{name}-{scheme}")
    page.emulate_media(color_scheme="light")


def test_in_a_container_a_folder_outside_the_repositories_folder_is_warned_about(
    page: Page, repos, repo, server_in_container, shot
):
    server = server_in_container
    log_in(page, server)
    dialog, where = other_folder(page)  # no sessions: New empty folder
    where.fill(f"{repos}/app")
    expect(dialog).to_contain_text("✓ Ready · branch main")
    expect(dialog.locator(".field-note.warn")).to_have_count(0)
    where.blur()
    shot(page, "inside")
    both_themes(page, shot, "hint-and-ok")

    where.fill(str(repo))
    expect(dialog).to_contain_text("✓ Ready · branch main")
    warning = dialog.locator(".field-note.warn")
    expect(warning).to_contain_text(OUTSIDE.format(repos))
    hint = look(dialog.locator(HINT).first)
    warned = look(warning)
    assert warned["ground"] != hint["ground"], (warned, hint)
    assert warned["stripeWidth"] == "0px", warned
    assert warned["size"] == "13px", warned
    agent(dialog).select_option("fake")
    expect(start_button(dialog)).to_be_enabled()
    where.blur()
    shot(page, "outside")
    both_themes(page, shot, "warning")

    pick_place(dialog, "Clone from URL…")
    dialog.get_by_role("textbox", name="Repository URL").fill("https://example.invalid/a/site.git")
    into = dialog.get_by_role("textbox", name="Clone into")
    expect(into).to_have_value(f"{repos}/site")
    expect(dialog.locator(".field-note.warn")).to_have_count(0)
    into.fill(str(repo.parent / "site"))
    expect(dialog.locator(".field-note.warn")).to_contain_text(OUTSIDE.format(repos))
    shot(page, "clone-outside")


@pytest.fixture
def server_in_container(monkeypatch, request):
    """The UI server as LADO's image runs it (LADO_CONTAINER), started after `repos`."""
    monkeypatch.setenv("LADO_CONTAINER", "1")
    return request.getfixturevalue("server")


def test_a_session_starts_from_the_new_session_window(page: Page, server, repo, shot):
    log_in(page, server)
    dialog, where = other_folder(page)  # no sessions: New empty folder
    where.fill(str(repo))
    expect(dialog).to_contain_text("✓ Ready · branch main")
    expect(name_field(dialog)).to_have_value("my-repo")
    agent(dialog).select_option("fake")
    shot(page, "window")

    start_button(dialog).click()
    expect(page).to_have_url(f"{server['url']}/sessions/my-repo/activity")
    expect(dialog).to_have_count(0)
    idle("my-repo")
    expect(page.get_by_role("toolbar", name="Team")).to_contain_text("supervisor")
    assert state.get_session("my-repo").provider == "fake"
    shot(page)


def test_a_session_starts_with_a_task(page: Page, server, repo, shot):
    """Task, a visible field, takes the human's first message; the session's chat shows it
    as the human's (capability session-first-message). The tracker key that starts it names
    the session (change session-name-from-task)."""
    log_in(page, server)
    dialog, where = other_folder(page)  # no sessions: New empty folder
    where.fill(str(repo))
    expect(dialog).to_contain_text("✓ Ready · branch main")
    expect(name_field(dialog)).to_have_value("my-repo")
    agent(dialog).select_option("fake")
    field = dialog.get_by_role("textbox", name="Task")
    expect(field).to_be_visible()
    expect(field).to_have_attribute("placeholder", "What should the team do?")
    field.fill("LAD-19: take it from the tracker.\nAsk me about the scope first.")
    expect(name_field(dialog)).to_have_value("lad-19")
    shot(page, "window")

    start_button(dialog).click()
    expect(page).to_have_url(f"{server['url']}/sessions/lad-19/activity")
    chat = page.get_by_role("log", name="Chat with the session")
    mine = chat.get_by_role("article", name="Message from you")
    expect(mine).to_contain_text("LAD-19: take it from the tracker.")
    expect(mine).to_contain_text("Ask me about the scope first.")
    [message] = [m for m in state.list_messages("lad-19") if m.sender == state.HUMAN]
    assert message.summary == runtime.FIRST_MESSAGE
    agent_helpers.wait_for(
        lambda: state.get_message("lad-19", message.id).state == state.DELIVERED,
        "the first message delivered",
        "lad-19",
    )
    shot(page, "chat")


def test_a_typed_name_starts_the_session_with_it_as_its_title(page: Page, server, repo, shot):
    """A name the human types is kept over the task; the session takes its plain form as its
    name and the text as its title (change session-name-from-task)."""
    log_in(page, server)
    dialog, where = other_folder(page)
    where.fill(str(repo))
    expect(dialog).to_contain_text("✓ Ready · branch main")
    agent(dialog).select_option("fake")
    name = name_field(dialog)
    name.fill("Review Kao")
    dialog.get_by_role("textbox", name="Task").fill("LAD-7: fix the thing")
    expect(dialog.locator(".launch-task")).to_contain_text(
        "Name shown as “Review Kao” · in links and branches: review-kao"
    )
    expect(name).to_have_value("Review Kao")
    shot(page, "typed")
    start_button(dialog).click()
    expect(page).to_have_url(f"{server['url']}/sessions/review-kao/activity")
    idle("review-kao")
    assert state.get_session("review-kao").title == "Review Kao"
    head = page.get_by_role("banner").locator(".session-head")
    expect(head.get_by_role("heading", level=1)).to_have_text("Review Kao")
    runtime.stop_session("review-kao")


def _box(locator) -> dict:
    box = locator.bounding_box()
    assert box is not None, locator
    return box


@pytest.mark.parametrize("width", [390, 768, 1440])
def test_names_label_row_at_each_width(page: Page, server, repo, shot, width):
    """Task's label row with Name on its right: on a phone the free room falls between
    `Task ⓘ` and `Name ⓘ` (F8, option B), and Name is no wider than 140 px; a taken
    automatic name is numbered, a typed one noted; Team opened says Kits."""
    runtime.start_session(str(repo), "my-repo", None, "fake")  # the folder's name, taken
    idle("my-repo")
    page.set_viewport_size({"width": width, "height": 900 if width > 760 else 844})
    log_in(page, server)
    dialog, where = other_folder(page)
    where.fill(str(repo))
    expect(dialog).to_contain_text("✓ Ready · branch main")
    name = name_field(dialog)
    expect(name).to_have_value("my-repo-2")
    expect(dialog.locator(".launch-task")).to_contain_text(
        "Name: my-repo exists already, so this one is my-repo-2."
    )
    head = dialog.locator(".task-head")
    task_label = head.locator("> .field-label label")
    task_tip = head.locator("> .field-label .info-tip")
    name_label = head.locator(".name-inline .field-label label")
    name_tip = head.locator(".name-inline .info-tip")
    assert abs(_box(task_label)["y"] - _box(name_label)["y"]) < 4  # one row
    inside = _box(task_tip)["x"] - (_box(task_label)["x"] + _box(task_label)["width"])
    between = _box(name_label)["x"] - (_box(task_tip)["x"] + _box(task_tip)["width"])
    inner = _box(name_tip)["x"] - (_box(name_label)["x"] + _box(name_label)["width"])
    assert between > 2 * max(inside, inner, 1), (inside, between, inner)
    if width <= 760:
        assert _box(name)["width"] <= 140.5, _box(name)
    shot(page, f"numbered-{width}", full_page=False)

    name.fill("Review Kao")
    expect(dialog.locator(".launch-task")).to_contain_text("Name shown as “Review Kao”")
    shot(page, f"typed-{width}", full_page=False)

    agent(dialog).select_option("fake")
    expect(dialog.get_by_role("group", name=re.compile("^Kits"))).to_be_visible()
    shot(page, f"team-{width}", full_page=False)


def test_a_role_in_two_kits_is_switched_off_from_the_refusal(page: Page, server, repo, shot):
    for kit in ("kit-a", "kit-b"):
        folder = repo.parent / "kits" / kit
        (folder / "agents").mkdir(parents=True)
        (folder / "kit.yaml").write_text(f"name: {kit}\nversion: 1.0.0\n")
        (folder / "agents" / "reviewer.md").write_text(
            f"---\nname: reviewer\ndescription: reviews for {kit}\n---\nReview.\n"
        )
        agent_helpers.install_kit(folder)
    log_in(page, server)
    dialog, where = other_folder(page)  # no sessions: New empty folder
    where.fill(str(repo))
    expect(dialog).to_contain_text("✓ Ready · branch main")
    agent(dialog).select_option("fake")
    add_kit(dialog).select_option("kit-a")
    add_kit(dialog).select_option("kit-b")
    start_button(dialog).click()
    expect(dialog.get_by_role("alert")).to_contain_text('agent "reviewer" is defined by two kits')
    dialog.get_by_role("button", name="Switch off reviewer of kit-b").click()
    expect(dialog.get_by_role("textbox", name="Switch off")).to_have_value("agent:reviewer@kit-b")
    expect(dialog.get_by_role("button", name="Switch off reviewer of kit-b")).to_be_disabled()
    dialog.get_by_role("button", name="Switch off reviewer of kit-a").scroll_into_view_if_needed()
    shot(page, "refused")

    start_button(dialog).click()
    expect(page).to_have_url(f"{server['url']}/sessions/my-repo/activity")
    assert state.get_session("my-repo").without == ["agent:reviewer@kit-b"]
    idle("my-repo")


def ground_of(page: Page, classes: str) -> str:
    """The computed ground of a note of `classes`, made for the look and removed."""
    return page.evaluate(
        "classes => { const el = document.createElement('span'); el.className = classes;"
        " document.body.append(el); const c = getComputedStyle(el).backgroundColor;"
        " el.remove(); return c; }",
        classes,
    )


def test_a_folder_that_will_not_do_shows_the_cores_reason(page: Page, server, tmp_path, shot):
    plain = tmp_path / "plain.txt"
    plain.write_text("not a folder")
    log_in(page, server)
    dialog, where = other_folder(page)  # no sessions: New empty folder
    where.fill(str(plain))
    expect(dialog).to_contain_text(f"{plain} is a file, not a folder")
    expect(start_button(dialog)).to_be_disabled()
    expect(dialog.locator(".launch-missing")).to_contain_text("To start: choose a place")
    # The CLIs checked: each `--version` may take seconds on a loaded machine.
    expect(agent(dialog)).to_be_enabled(timeout=30_000)
    shot(page)
    # A refusal is a red panel: its ground is neither a hint's nor a warning's.
    refusal = dialog.locator(".field-note.bad", has_text="is a file, not a folder")
    refused = look(refusal)
    hint = {"ground": ground_of(page, "field-note")}
    warn_ground = ground_of(page, "field-note warn")
    assert refused["ground"] not in (hint["ground"], warn_ground), (refused, hint, warn_ground)
    assert refused["stripeWidth"] == "0px" and refused["size"] == "13px", refused
    icon = refusal.evaluate("el => getComputedStyle(el, '::before').content")
    assert icon == '"!"', icon
    both_themes(page, shot, "refusal")


def test_on_a_phone_the_window_is_a_sheet_whose_footer_stays_in_view(
    page: Page, repos, repo, server_in_container, shot
):
    """At 390x844 with a warning and Team open, the start button is in view without a
    scroll; the body scrolls under it (capability new-session-window)."""
    page.set_viewport_size({"width": 390, "height": 844})
    log_in(page, server_in_container)
    dialog, where = other_folder(page)  # no sessions: New empty folder
    where.fill(str(repo))
    expect(dialog.locator(".field-note.warn")).to_contain_text(OUTSIDE.format(repos))
    agent(dialog).select_option("fake")
    where.blur()
    start = start_button(dialog)
    expect(start).to_be_enabled()
    expect(start).to_be_in_viewport(ratio=1)
    box = dialog.bounding_box()
    assert (box["width"], box["height"]) == (390, 844), box  # the full-screen sheet
    assert start.bounding_box()["height"] >= 44
    body = dialog.locator(".launch-body")
    assert body.evaluate("el => el.scrollHeight > el.clientHeight")
    shot(page, "team-open", full_page=False)


def test_a_folder_without_commits_shows_the_command_that_makes_one(
    page: Page, server, tmp_path, shot
):
    empty = tmp_path / "empty"
    subprocess.run(["git", "init", "-q", str(empty)], check=True)
    log_in(page, server)
    dialog, where = other_folder(page)  # no sessions: New empty folder
    where.fill(str(empty))
    expect(dialog).to_contain_text(f"{empty} has no commits yet")
    expect(dialog).to_contain_text("Make a first commit, in that folder:")
    command = "git add -A && git commit -m 'First commit'"
    expect(dialog.locator("code", has_text=command)).to_be_visible()
    expect(dialog.get_by_role("button", name="Copy command")).to_be_visible()
    expect(start_button(dialog)).to_be_disabled()
    expect(agent(dialog)).to_be_enabled(timeout=30_000)
    shot(page)


@pytest.fixture
def shop(repos):
    """The workspace of `repos` with the project shop titled Shop and its repository
    frontend; the project's folder."""
    from lado import projects

    projects.create("shop", "Shop")
    agent_helpers.init_repo(projects.folder("shop") / "frontend")
    return projects.folder("shop")


def test_a_folder_in_a_project_is_refused_with_the_projects_command(
    page: Page, shop, server, repos, shot
):
    log_in(page, server)
    dialog, where = other_folder(page)  # no sessions: New empty folder
    where.focus()
    folders = dialog.get_by_role("listbox", name="Folders")
    expect(folders.get_by_role("option")).to_have_text(["api/", "app/"])  # no projects/
    shot(page, "where")
    frontend = shop / "frontend"
    where.fill(str(frontend))
    refusal = dialog.locator(".field-note.bad")
    expect(refusal).to_contain_text(
        f"{frontend} belongs to the project Shop: start a session in the project"
    )
    expect(refusal).to_contain_text("Start a session in the project:")
    expect(refusal.locator("code")).to_have_text("lado start --project shop --repo frontend")
    expect(refusal.get_by_role("button", name="Copy command")).to_be_visible()
    expect(start_button(dialog)).to_be_disabled()
    expect(agent(dialog)).to_be_enabled(timeout=30_000)
    where.blur()
    shot(page, "refused")


def test_the_session_list_row_has_only_the_entrys_menu(page: Page, server, repo, shot):
    session = running_session(repo)
    log_in(page, server, f"/sessions/{session}")
    row = page.get_by_role("navigation", name="Sessions").get_by_role("listitem")
    row.hover()
    expect(row.get_by_role("button")).to_have_count(1)
    row.get_by_role("button", name=f"Actions for {session}").click()
    menu = page.get_by_role("menu", name=session)
    expect(menu.get_by_role("menuitem")).to_have_text(["Rename…", "Copy link", "Open in new tab"])
    expect(menu.get_by_role("menuitem", name="Open in new tab")).to_have_attribute(
        "href", f"/sessions/{session}"
    )
    shot(page, "menu")

    link = f"{server['url']}/sessions/{session}"
    page.context.grant_permissions(["clipboard-read", "clipboard-write"], origin=server["url"])
    menu.get_by_role("menuitem", name="Copy link").click()
    expect(row.get_by_role("status")).to_have_text("Link copied")
    expect(menu).to_have_count(0)
    assert page.evaluate("navigator.clipboard.readText()") == link
    shot(page, "copied")

    # Without the Clipboard API (http from another machine) the legacy copy copies it.
    page.evaluate("navigator.clipboard.writeText('stale')")
    page.evaluate(
        "Object.defineProperty(navigator, 'clipboard', {value: undefined, configurable: true})"
    )
    more = row.get_by_role("button", name=f"Actions for {session}")
    more.click()
    menu.get_by_role("menuitem", name="Copy link").click()
    expect(row.get_by_role("status")).to_have_text("Link copied")
    expect(page.get_by_role("dialog")).to_have_count(0)
    expect(more).to_be_focused()
    assert page.evaluate("document.querySelectorAll('body > textarea').length") == 0
    shot(page, "copied-without-api")
    page.evaluate("delete navigator.clipboard")  # the API again, to read what was copied
    assert page.evaluate("navigator.clipboard.readText()") == link

    # When no copy works the address is shown to copy by hand.
    page.evaluate(
        """() => {
          Object.defineProperty(navigator, 'clipboard', {value: undefined, configurable: true});
          document.execCommand = () => false;
        }"""
    )
    more.click()
    menu.get_by_role("menuitem", name="Copy link").click()
    by_hand = page.get_by_role("dialog", name=f"Link to {session}")
    expect(by_hand.get_by_role("textbox", name="Link")).to_have_value(link)
    expect(by_hand).to_contain_text("Press ⌘C / Ctrl+C to copy")
    shot(page)
    page.keyboard.press("Escape")
    expect(by_hand).to_have_count(0)


def test_stop_names_the_open_questions_it_closes(page: Page, server, repo, shot):
    session = running_session(repo)
    runtime.ask_human(session, "supervisor", "Which port?")
    runtime.ask_human(session, "supervisor", "Ship it?")
    log_in(page, server, f"/sessions/{session}")
    head = page.get_by_role("banner").locator(".session-head")
    head.get_by_role("button", name="Stop session…").click()
    asked = page.get_by_role("dialog", name=f'Stop session "{session}"?')
    expect(asked.get_by_role("listitem").nth(1)).to_have_text("2 open questions to you are closed")
    shot(page)


def test_stop_from_the_session_head(page: Page, server, repo, shot):
    session = running_session(repo)
    log_in(page, server, f"/sessions/{session}")
    head = page.get_by_role("banner").locator(".session-head")
    head.get_by_role("button", name="Stop session…").hover()
    expect(page.get_by_role("tooltip")).to_have_text("Stop session…")
    shot(page, "running")

    head.get_by_role("button", name="Stop session…").click()
    asked = page.get_by_role("dialog", name=f'Stop session "{session}"?')
    expect(asked).to_contain_text("its agent is closed")
    expect(asked).to_contain_text("you can resume it later")
    # Whole, not cut by the session's scrolling box: its left edge is its own.
    box = asked.bounding_box()
    edge = page.evaluate(
        "([x, y]) => document.elementFromPoint(x, y).closest('[role=dialog]')?.ariaLabel ?? null",
        [box["x"] + 4, box["y"] + box["height"] / 2],
    )
    assert edge == f'Stop session "{session}"?'
    shot(page, "asked")

    asked.get_by_role("button", name=f"Stop {session}").click()
    expect(page.get_by_role("button", name="Resume session")).to_be_visible()
    expect(head.get_by_role("button", name="Forget…")).to_be_visible()
    expect(head.get_by_role("button", name="Stop session…")).to_have_count(0)
    assert state.get_session(session).stopped_at
    shot(page)


def test_resume_a_stopped_session(page: Page, server, repo, shot):
    session = stopped_session(repo)
    log_in(page, server, f"/sessions/{session}")
    page.locator(".stopped-bar").get_by_role("button", name="Resume session").click()
    dialog = page.get_by_role("dialog", name="Resume session")
    expect(dialog.locator(".resume-status")).to_contain_text(f"{session} · stopped")
    expect(dialog.get_by_role("group", name="Where").locator(".where-fixed")).to_have_text(
        f"{repo.name} {repo}"
    )
    expect(dialog.get_by_role("combobox", name="Where")).to_have_count(0)
    expect(dialog.get_by_role("textbox", name="Message")).to_be_visible()
    shot(page, "window")
    expect(agent(dialog)).to_have_value("fake", timeout=30_000)  # CLIs checked

    dialog.get_by_role("button", name=f"Resume {session}").click()
    expect(dialog).to_have_count(0)
    idle(session)
    head = page.get_by_role("banner").locator(".session-head")
    expect(head.get_by_role("button", name="Resume…")).to_have_count(0)
    expect(page.locator(".stopped-bar")).to_have_count(0)
    expect(page.get_by_role("textbox", name="Write to the supervisor…")).to_be_visible()
    assert state.get_session(session).stopped_at is None
    shot(page)


def test_resume_is_off_while_the_sessions_provider_cannot_run(page: Page, server, repo, shot):
    session = stopped_session(repo)
    with state.connect() as db:
        db.execute("UPDATE sessions SET provider = ? WHERE name = ?", ("gone", session))
    log_in(page, server, f"/sessions/{session}")
    page.locator(".stopped-bar").get_by_role("button", name="Resume session").click()
    dialog = page.get_by_role("dialog", name="Resume session")
    refusal = dialog.locator(".field-note.bad")
    expect(refusal).to_have_text("unknown agent CLI gone", timeout=30_000)  # CLIs checked
    resume = dialog.get_by_role("button", name=f"Resume {session}")
    expect(resume).to_be_disabled()
    expect(agent(dialog)).to_have_value("gone")
    shot(page, "refused")

    agent(dialog).select_option("fake")
    expect(refusal).to_have_count(0)
    expect(resume).to_be_enabled()
    shot(page, "picked")


# A CLI without the login its agents need (openspec change refuse-start-without-login): the
# fake provider "fake-login", logged in while its marker file exists.


def stopped_login_session(repo, marker) -> str:
    """A stopped session of "fake-login" in `repo`, its login gone since."""
    session = f"ui-{uuid.uuid4().hex[:6]}"
    marker.write_text("logged in")
    runtime.start_session(str(repo), session, None, "fake-login")
    runtime.stop_session(session)
    marker.unlink()
    return session


def test_a_cli_without_its_login_is_greyed_out_and_leads_to_settings(
    page: Page, logins, server, repo, shot
):
    page.set_viewport_size({"width": 1280, "height": 900})
    stopped_login_session(repo, logins)  # the folder's last session: fake-login's
    log_in(page, server)
    dialog = new_session(page)  # on the last place: the folder of the fake-login session
    expect(dialog).to_contain_text("✓ Ready · branch main")
    select = dialog.get_by_role("combobox", name="Agent")  # Team opens on the refusal
    option = select.locator('option[value="fake-login"]')
    expect(option).to_be_disabled(timeout=30_000)  # CLIs checked
    expect(option).to_have_text(re.compile(r" · not logged in$"))
    expect(select).to_have_value("")
    note = dialog.locator(".field-note.bad", has_text="is not logged in: its agents cannot start.")
    expect(note).to_have_text("Fake agent is not logged in: its agents cannot start. Log in first")
    start = start_button(dialog)
    expect(start).to_be_disabled()
    expect(dialog.locator(".launch-missing")).to_contain_text("log in to Fake agent")
    shot(page, "refused")

    note.get_by_role("button", name="Log in first").click()
    expect(dialog).to_have_count(0)
    # Its row on Agent CLIs, in view, the focus on its login button (else its name).
    expect(page).to_have_url(re.compile("/settings/agent-clis#fake-login$"))
    expect(page.get_by_role("heading", name="Agent CLIs", exact=True)).to_be_visible()
    row = page.locator("li#fake-login")
    expect(row).to_be_in_viewport()
    expect(row.locator(":focus")).to_have_count(1)
    shot(page, "arrived")

    logins.write_text("logged in")
    new_session(page)
    select = agent(dialog)
    expect(select).to_have_value("fake-login", timeout=30_000)
    expect(option).not_to_have_text(re.compile("not logged in"))
    expect(note).to_have_count(0)
    shot(page, "logged-in")
    start.click()
    expect(page).to_have_url(f"{server['url']}/sessions/my-repo/activity")
    idle("my-repo")
    assert state.get_session("my-repo").provider == "fake-login"
    runtime.stop_session("my-repo")


def test_resume_without_the_login_is_disabled_and_leads_to_settings(
    page: Page, logins, server, repo, shot
):
    session = stopped_login_session(repo, logins)
    log_in(page, server, f"/sessions/{session}")
    page.locator(".stopped-bar").get_by_role("button", name="Resume session").click()
    dialog = page.get_by_role("dialog", name="Resume session")
    note = dialog.locator(".field-note.bad", has_text="is not logged in")
    expect(note).to_have_text(
        "Fake agent is not logged in: its agents cannot start. Log in first",
        timeout=30_000,  # CLIs checked
    )
    select = agent(dialog)
    expect(select).to_have_value("fake-login")
    expect(select.locator('option[value="fake-login"]')).to_be_disabled()
    expect(dialog.get_by_role("button", name=f"Resume {session}")).to_be_disabled()
    shot(page, "window")
    note.get_by_role("button", name="Log in first").click()
    expect(dialog).to_have_count(0)
    expect(page).to_have_url(re.compile("/settings/agent-clis#fake-login$"))
    expect(page.locator("li#fake-login").locator(":focus")).to_have_count(1)
    assert state.get_session(session).stopped_at


def test_a_start_that_records_the_trust_shows_no_warnings(page: Page, trusting, server, repo, shot):
    """LADO's own write into Claude Code's config goes to loop.log only (LAD-163)."""
    log_in(page, server)
    dialog, where = other_folder(page)
    where.fill(str(repo))
    expect(dialog).to_contain_text("✓ Ready · branch main")
    agent(dialog).select_option("fake")
    start_button(dialog).click()
    expect(page).to_have_url(f"{server['url']}/sessions/my-repo/activity")
    idle("my-repo")
    expect(page.get_by_role("toolbar", name="Team")).to_contain_text("supervisor")
    expect(page.get_by_text("Warnings:")).to_have_count(0)
    log = (state.home() / "loop.log").read_text()
    note = f"LADO recorded Fake agent's trust in {repo.resolve()} in {trusting.path}"
    assert f"my-repo: supervisor: {note}" in log
    shot(page)
    runtime.stop_session("my-repo")


@pytest.fixture
def trusting(claude_config, monkeypatch):
    """The fake agent asks as Claude Code does whether to trust its folder, which Claude
    Code's config trusts not: LADO records it (fake_provider.py); before `server`."""
    monkeypatch.setenv("FAKE_AGENT_TRUST", "1")
    claude_config.trust()
    return claude_config


def test_the_resume_notice_stands_above_the_tabs(page: Page, server, repo, shot):
    session = stopped_session(repo)
    log_in(page, server, f"/sessions/{session}")
    page.locator(".stopped-bar").get_by_role("button", name="Resume session").click()
    dialog = page.get_by_role("dialog", name="Resume session")
    expect(agent(dialog)).to_have_value("fake", timeout=30_000)  # CLIs checked
    agent(dialog).select_option("fake-paste")
    dialog.get_by_role("button", name=f"Resume {session}").click()
    expect(dialog).to_have_count(0)
    idle(session)
    notice = page.locator(".started-notice")
    expect(notice.get_by_role("status")).to_contain_text("Resumed with new settings:")
    expect(notice).to_contain_text("fake-paste")

    def gaps() -> dict:
        return page.evaluate(
            """() => {
              const box = (selector) => document.querySelector(selector)?.getBoundingClientRect();
              const bar = box(".topbar").bottom;
              const notice = box(".started-notice");
              return {
                above: notice ? notice.top - bar : null,
                below: notice ? box(".session-tabs").top - notice.bottom : null,
                tabs: box(".session-tabs").top - bar,
              };
            }"""
        )

    # 12 px under the top bar, 10 px above the tabs.
    found = gaps()
    assert (found["above"], found["below"]) == (12, 10), found
    shot(page, "notice")

    notice.get_by_role("button", name="Close").click()
    expect(notice).to_have_count(0)
    assert gaps()["tabs"] == 0
    shot(page, "closed")


def test_forget_a_stopped_session(page: Page, server, repo, shot):
    session = stopped_session(repo)
    log_in(page, server, f"/sessions/{session}")
    # The name stays on one line beside the status and the icons, its whole text in a tooltip.
    head = page.get_by_role("banner").locator(".session-head")
    name = head.locator("h1")
    expect(name.get_by_role("button")).to_have_attribute("title", session)
    assert name.bounding_box()["height"] < 36
    expect(head.get_by_role("button", name="Session actions")).to_have_count(0)
    head.get_by_role("button", name="Forget…").focus()
    expect(page.get_by_role("tooltip")).to_have_text("Forget…")
    shot(page, "stopped")
    head.get_by_role("button", name="Forget…").click()
    asked = page.get_by_role("dialog", name=f'Forget session "{session}"?')
    expect(asked).to_contain_text("This cannot be undone.")
    forget = asked.get_by_role("button", name=f"Forget {session}")
    expect(forget).to_be_enabled()  # the preview came: no open runs to tick
    shot(page, "asked")

    forget.click()
    expect(page).to_have_url(f"{server['url']}/sessions")
    expect(page.get_by_role("navigation", name="Sessions").get_by_role("link")).to_have_count(0)
    assert state.get_session(session) is None
    shot(page)


# Forget stopped sessions and Stop and forget (openspec change forget-stopped-sessions)


def stopped_band(page: Page):
    return (
        page.get_by_role("navigation", name="Sessions")
        .get_by_role("region", name="Stopped")
        .locator("h3")
    )


def test_forget_stopped_sessions(page: Page, server, repo, shot):
    page.set_viewport_size({"width": 1280, "height": 900})
    first, second, third = (stopped_session(repo) for _ in range(3))
    running = running_session(repo)
    log_in(page, server)
    sessions = page.get_by_role("navigation", name="Sessions")
    bin_ = stopped_band(page).get_by_role("button", name="Forget stopped sessions…")
    expect(bin_).to_be_visible()
    expect(
        sessions.get_by_role("region", name="Running").get_by_role(
            "button", name="Forget stopped sessions…"
        )
    ).to_have_count(0)
    bin_.hover()
    expect(page.get_by_role("tooltip")).to_have_text("Forget stopped sessions…")
    shot(page, "band")

    bin_.click()
    asked = page.get_by_role("dialog", name="Forget stopped sessions?")
    expect(asked.get_by_role("listitem")).to_have_count(3)
    expect(asked.get_by_role("checkbox", name="All 3")).to_be_checked()
    forget = asked.get_by_role("button", name="Forget 3 sessions")
    expect(forget).to_be_enabled()  # the previews came: no open runs
    expect(asked.get_by_role("button", name="Cancel")).to_be_focused()
    asked.get_by_role("checkbox", name=re.compile(f"^{third}")).uncheck()
    forget = asked.get_by_role("button", name="Forget 2 sessions")
    shot(page, "window")

    forget.click()
    expect(asked).to_have_count(0)
    for gone in (first, second):
        expect(sessions.get_by_role("link", name=gone)).to_have_count(0)
        assert state.get_session(gone) is None
    assert state.get_session(third) is not None
    assert state.get_session(running) is not None
    expect(stopped_band(page).get_by_role("button", name="Stopped 1")).to_be_visible()
    shot(page)


def stopped_with_an_open_run(repo) -> str:
    """A stopped session of the fake agent whose run build/x is still open."""
    kit = repo.parent / "kits" / "uibuild"
    (kit / "flows").mkdir(parents=True, exist_ok=True)
    (kit / "kit.yaml").write_text("name: uibuild\nversion: 1.0.0\n")
    (kit / "flows" / "build.yaml").write_text(BUILD)
    agent_helpers.install_kit(kit)
    session = f"ui-{uuid.uuid4().hex[:6]}"
    runtime.start_session(str(repo), session, None, "fake", ["default", "uibuild"])
    idle(session)
    runs.start(session, "build", "Add a login page", name="x")
    runtime.stop_session(session)
    return session


def test_forget_stopped_sessions_open_runs(page: Page, server, repo, shot):
    page.set_viewport_size({"width": 1280, "height": 900})
    plain = stopped_session(repo)
    busy = stopped_with_an_open_run(repo)
    log_in(page, server)
    stopped_band(page).get_by_role("button", name="Forget stopped sessions…").click()
    asked = page.get_by_role("dialog", name="Forget stopped sessions?")
    expect(asked).to_contain_text("1 open run")
    switch = asked.get_by_role("checkbox", name=f"Also forget their 1 open run ({busy})")
    expect(switch).not_to_be_checked()
    expect(asked).to_contain_text(f"While this is off, {busy} stays.")
    shot(page, "switch-off")
    asked.get_by_role("button", name="Forget 1 session").click()
    expect(asked).to_have_count(0)
    assert state.get_session(plain) is None
    assert state.get_session(busy) is not None  # its open run kept it

    stopped_band(page).get_by_role("button", name="Forget stopped sessions…").click()
    asked.get_by_role("checkbox", name=f"Also forget their 1 open run ({busy})").check()
    asked.get_by_role("button", name="Forget 1 session").click()
    expect(asked).to_have_count(0)
    assert state.get_session(busy) is None


def test_stop_and_forget(page: Page, server, repo, shot):
    session = running_session(repo)
    log_in(page, server, f"/sessions/{session}")
    page.get_by_role("banner").locator(".session-head").get_by_role(
        "button", name="Stop session…"
    ).click()
    asked = page.get_by_role("dialog", name=f'Stop session "{session}"?')
    expect(asked).to_contain_text("its agent is closed")
    both = asked.get_by_role("button", name="Stop and forget")
    expect(both).to_be_enabled()
    both.hover()
    expect(page.get_by_role("tooltip")).to_have_text("Stops it, then deletes its history for good")
    shot(page, "asked")

    both.click()
    expect(page).to_have_url(f"{server['url']}/sessions")
    expect(page.get_by_role("navigation", name="Sessions").get_by_role("link")).to_have_count(0)
    assert state.get_session(session) is None
    shot(page)


# Clone from URL (openspec change clone-from-url)


def clone_window(page: Page, server, url: str, into) -> object:
    log_in(page, server)
    dialog = new_session(page)
    pick_place(dialog, "Clone from URL…")
    dialog.get_by_role("textbox", name="Repository URL").fill(url)
    dialog.get_by_role("textbox", name="Clone into").fill(str(into))
    expect(dialog).to_contain_text("✓ Found")
    return dialog


def test_a_session_starts_in_a_clone_of_a_url(page: Page, git_config, server, tmp_path, shot):
    url = agent_helpers.bare_remote(tmp_path)
    into = tmp_path / "work" / "app"
    dialog = clone_window(page, server, url, into)
    expect(dialog).to_contain_text("✓ New folder")
    expect(dialog.get_by_label("Branch")).to_have_value("main")
    dialog.get_by_label("Branch").select_option("develop")
    agent(dialog).select_option("fake")
    expect(name_field(dialog)).to_have_value("app")
    shot(page, "form")

    dialog.get_by_role("button", name="Clone and start in app").click()
    expect(page).to_have_url(f"{server['url']}/sessions/app/activity", timeout=30_000)
    idle("app")
    assert git_workspace.local(str(into)).current_branch() == "develop"
    assert state.get_session("app").repo == str(into.resolve())


def test_a_clone_shows_its_progress_and_cancel_clone_stops_it(
    page: Page, git_config, slow_clone, server, tmp_path, shot
):
    into = tmp_path / "work" / "app"
    dialog = clone_window(page, server, slow_clone, into)
    agent(dialog).select_option("fake")
    dialog.get_by_role("button", name="Clone and start in app").click()
    expect(dialog.get_by_role("progressbar", name="Clone")).to_be_visible()
    expect(dialog).to_contain_text("Receiving objects")
    expect(dialog.get_by_role("button", name="Close")).to_be_disabled()
    page.keyboard.press("Escape")
    expect(dialog).to_be_visible()
    shot(page, "progress")

    dialog.get_by_role("button", name="Cancel clone").click()
    expect(dialog).to_contain_text("the clone was cancelled", timeout=15_000)
    expect(dialog.get_by_role("button", name="Clone and start in app")).to_be_enabled()
    assert not into.exists()
    assert [p.name for p in into.parent.iterdir() if ".clone-" in p.name] == []


def test_a_clone_there_already_is_used_as_it_is(page: Page, git_config, server, tmp_path, shot):
    url = agent_helpers.bare_remote(tmp_path)
    into = tmp_path / "app"
    subprocess.run(["git", "clone", "-q", url, str(into)], check=True)
    dialog = clone_window(page, server, url, into)
    expect(dialog).to_contain_text("is already a clone of this repository")
    expect(dialog).to_contain_text("LADO will use it as it is: no clone, no pull, no branch switch")
    shot(page, "use-this-clone")

    dialog.get_by_role("button", name="Use this clone").click()
    expect(dialog.get_by_role("combobox", name="Where")).to_have_value("app")
    expect(dialog.locator(".place-box .place-sub")).to_have_text(str(into))
    expect(dialog).to_contain_text("✓ Ready · branch main")


def test_a_page_reloaded_during_a_clone_cancels_it_at_once(
    page: Page, git_config, slow_clone, server, tmp_path, shot
):
    into = tmp_path / "work" / "app"
    dialog = clone_window(page, server, slow_clone, into)
    agent(dialog).select_option("fake")
    dialog.get_by_role("button", name="Clone and start in app").click()
    expect(dialog).to_contain_text("Receiving objects")
    [call] = agent_helpers.fake_git_calls(tmp_path / "fake")
    page.reload()  # pagehide: the window's beacon, long before clone.ABANDONED

    def ended():
        temps = [p for p in into.parent.iterdir() if ".clone-" in p.name]
        return not temps and agent_helpers.gone(call["pid"]) and agent_helpers.gone(call["child"])

    agent_helpers.wait_for(ended, "the clone cancelled by the beacon", "none", timeout=15)
    assert not into.exists()


# From scratch (openspec change start-from-scratch)


@pytest.fixture
def projects(tmp_path, monkeypatch, git_config):
    """Where a fresh start goes (LADO_REPOS) and a git that knows the author, both taken
    before `server`, so the server's process has them; the folder."""
    folder = tmp_path / "projects"
    folder.mkdir()
    monkeypatch.setenv("LADO_REPOS", str(folder))
    return folder


def scratch_window(page: Page, server):
    log_in(page, server)
    dialog = new_session(page)
    expect(dialog.get_by_role("combobox", name="Where")).to_have_value("New empty folder")
    return dialog


def test_a_first_session_from_scratch(page: Page, projects, server, shot):
    dialog = scratch_window(page, server)
    folder_name = dialog.get_by_role("textbox", name="Folder name")
    expect(folder_name).to_be_focused()
    expect(dialog.locator(".launch-body > *").first).to_contain_text("Where")  # no message above
    folder_name.fill("Сайт кофейни")
    expect(dialog).to_contain_text("folder sait-kofeini")
    expect(dialog).to_contain_text("Also the session’s name.")
    expect(name_field(dialog)).to_have_count(0)
    agent(dialog).select_option("fake")
    create = dialog.get_by_role("button", name="Create and start")
    expect(create).to_be_enabled()
    shot(page, "window")

    create.click()
    expect(page).to_have_url(f"{server['url']}/sessions/sait-kofeini/activity")
    head = page.get_by_role("banner").locator(".session-head")
    expect(head.get_by_role("heading", level=1)).to_have_text("Сайт кофейни")
    idle("sait-kofeini")
    log = subprocess.run(
        ["git", "-C", str(projects / "sait-kofeini"), "log", "--format=%s"],
        capture_output=True,
        text=True,
    )
    assert log.stdout == "Start from scratch\n"
    shot(page, "started")


def test_start_from_scratch_here(page: Page, projects, server, tmp_path, shot):
    empty = tmp_path / "Documents" / "coffee-site"
    empty.mkdir(parents=True)
    log_in(page, server)
    dialog, where = other_folder(page)
    where.fill(str(empty))
    expect(dialog).to_contain_text("The folder is empty: LADO can start it from scratch.")
    here = dialog.get_by_role("button", name="Start from scratch here")
    expect(here).to_be_visible()
    shot(page, "folder")

    here.click()
    expect(dialog.get_by_role("combobox", name="Where")).to_have_value("New empty folder")
    expect(dialog.get_by_role("textbox", name="Folder name")).to_have_value("coffee-site")
    agent(dialog).select_option("fake")
    expect(dialog.get_by_role("button", name="Create and start")).to_be_enabled(timeout=30_000)
    shot(page, "scratch")


NO_AUTHOR = "Agents need a name and email to sign their commits, and none is set yet."


def test_no_author_leads_to_settings(page: Page, projects, git_config, server, shot):
    git_config.write_text("")
    dialog = scratch_window(page, server)
    dialog.get_by_role("textbox", name="Folder name").fill("Сайт кофейни")
    expect(dialog).to_contain_text(NO_AUTHOR)
    link = dialog.get_by_role("link", name="Set the commit author in Settings (opens a new tab)")
    expect(link).to_have_attribute("href", "/settings/git-servers?author")
    expect(dialog.get_by_role("button", name="Copy command")).to_have_count(0)
    agent(dialog).select_option("fake")
    expect(dialog.get_by_role("button", name="Create and start")).to_be_disabled()
    expect(dialog.locator(".launch-missing")).to_contain_text("set the commit author")
    shot(page)


def test_no_author_in_the_container_leads_to_settings_too(
    page: Page, projects, git_config, server_in_container, shot
):
    git_config.write_text("")
    dialog = scratch_window(page, server_in_container)
    dialog.get_by_role("textbox", name="Folder name").fill("Сайт кофейни")
    expect(dialog).to_contain_text(NO_AUTHOR)
    expect(dialog).not_to_contain_text("LADO_GIT_NAME")
    expect(dialog.locator("code", has_text="docker compose up -d")).to_have_count(0)
    expect(dialog.get_by_role("button", name="Create and start")).to_be_disabled()
    shot(page)


def test_a_recent_repository_nobody_signs_shows_the_note_until_an_author_is_set(
    page: Page, git_config, repo, server, shot
):
    """A place that is there where nobody signs (openspec change new-session-needs-author):
    the note instead of `✓ Ready` and the start off; LADO's author set, Check again turns it
    Ready."""
    git_config.write_text("")
    for key in ("user.name", "user.email"):
        subprocess.run(["git", "-C", str(repo), "config", "--unset", key], check=True)
    state.set_commit_author("Ann Lee", "ann@example.com")
    stopped_session(repo)
    state.clear_commit_author()
    log_in(page, server)
    dialog = new_session(page)
    expect(dialog.get_by_role("combobox", name="Where")).to_have_value(repo.name)
    expect(dialog).to_contain_text(NO_AUTHOR)
    expect(dialog.locator(".place-line")).to_contain_text("Branch main")
    expect(dialog.locator(".place-line")).not_to_contain_text("Ready")
    agent(dialog).select_option("fake")
    start = dialog.locator(".launch-buttons .primary")
    expect(start).to_be_disabled()
    expect(dialog.locator(".launch-missing")).to_contain_text("set the commit author")
    shot(page, "nobody")

    state.set_commit_author("Ann Lee", "ann@example.com")
    dialog.get_by_role("button", name="Check again").click()
    expect(dialog).to_contain_text("✓ Agents commit as Ann Lee <ann@example.com>.")
    expect(dialog.locator(".place-line")).to_contain_text("✓ Ready · branch main")
    expect(dialog).not_to_contain_text(NO_AUTHOR)
    expect(start).to_be_enabled(timeout=30_000)
    shot(page, "found")


def test_resume_of_a_session_nobody_signs_shows_the_note_until_an_author_is_set(
    page: Page, git_config, repo, server, shot
):
    """The Resume window where nobody signs (openspec change resume-needs-author): the note
    under Where and Resume off; LADO's author set, Check again shows who commits, Resume on."""
    git_config.write_text("")
    for key in ("user.name", "user.email"):
        subprocess.run(["git", "-C", str(repo), "config", "--unset", key], check=True)
    state.set_commit_author("Ann Lee", "ann@example.com")
    session = stopped_session(repo)
    state.clear_commit_author()
    log_in(page, server, f"/sessions/{session}")
    page.locator(".stopped-bar").get_by_role("button", name="Resume session").click()
    dialog = page.get_by_role("dialog", name="Resume session")
    where = dialog.get_by_role("group", name="Where")
    expect(where).to_contain_text(NO_AUTHOR)
    resume = dialog.get_by_role("button", name=f"Resume {session}")
    expect(agent(dialog)).to_have_value("fake", timeout=30_000)  # CLIs checked
    expect(resume).to_be_disabled()
    expect(dialog.locator(".launch-missing")).to_contain_text("set the commit author")
    shot(page, "nobody")

    state.set_commit_author("Ann Lee", "ann@example.com")
    where.get_by_role("button", name="Check again").click()
    expect(where).to_contain_text("✓ Agents commit as Ann Lee <ann@example.com>.")
    expect(where).not_to_contain_text(NO_AUTHOR)
    expect(resume).to_be_enabled(timeout=30_000)
    shot(page, "found")


# The window's scenarios (openspec change new-session-window)


def test_scenario_1_a_new_session_beside_a_stopped_one_with_a_task(page: Page, server, repo, shot):
    """The latest session ran in the folder and is stopped: the window opens on it with one
    button, Start new session, the main one, and no Resume (LAD-261); `<name>-2` until a
    task names it, then the task's name, with the task as its first message, and the stopped
    session stays stopped."""
    runtime.start_session(str(repo), "my-repo", None, "fake")
    idle("my-repo")
    agent_helpers.wait_for(lambda: loop.running("my-repo"), "the session loop", "my-repo")
    runtime.stop_session("my-repo")
    log_in(page, server)
    dialog = new_session(page)
    expect(dialog.get_by_role("combobox", name="Where")).to_have_value(repo.name)
    task = dialog.get_by_role("textbox", name="Task")
    expect(task).to_be_focused()
    expect(dialog.locator(".place-line")).to_contain_text("· Session my-repo stopped here")
    fresh = dialog.get_by_role("button", name="Start new session my-repo-2")
    expect(fresh).to_have_class("primary")
    expect(dialog.get_by_role("button", name="Resume my-repo")).to_have_count(0)
    expect(dialog.locator(".launch-buttons button")).to_have_text(
        ["Cancel", "Start new session my-repo-2"]
    )
    expect(name_field(dialog)).to_have_value("my-repo-2")
    expect(dialog.locator(".team-sum")).not_to_contain_text("Name")
    shot(page, "a")
    for width in (1440, 390):
        page.set_viewport_size({"width": width, "height": 900 if width > 760 else 844})
        shot(page, f"a-{width}", full_page=False)
    page.set_viewport_size({"width": 1440, "height": 900})

    task.fill("LAD-12 Add a contact form")
    fresh = dialog.get_by_role("button", name="Start new session lad-12")
    expect(fresh).to_have_class("primary")
    expect(dialog.locator(".place-line")).to_contain_text("· Session my-repo stopped here")
    shot(page, "a2")
    fresh.click()
    expect(page).to_have_url(f"{server['url']}/sessions/lad-12/activity")
    chat = page.get_by_role("log", name="Chat with the session")
    expect(chat.get_by_role("article", name="Message from you")).to_contain_text(
        "LAD-12 Add a contact form"
    )
    idle("lad-12")
    assert state.get_session("my-repo").stopped_at is not None
    runtime.stop_session("lad-12")


def test_where_lists_recent_places_and_a_project_repository_starts_in_its_project(
    page: Page, shop, server, repo, shot
):
    """A session of the project's repository and one of a folder: Where's Recent has both,
    the project's with `in project Shop`; picking it starts in the project."""
    runtime.start_session(None, "shop-frontend", None, "fake", project="shop", repo_name="frontend")
    idle("shop-frontend")
    runtime.stop_session("shop-frontend")
    running_session(repo)  # the latest: the folder
    log_in(page, server)
    dialog = new_session(page)
    expect(dialog.get_by_role("combobox", name="Where")).to_have_value(repo.name)
    pick_place(dialog, re.compile("^frontend"))  # opens the list, the project's item
    expect(dialog.get_by_role("combobox", name="Where")).to_have_value("frontend")
    expect(dialog.locator(".place-box .place-sub")).to_have_text("in project Shop")
    expect(dialog.get_by_role("button", name="Start new session in Shop")).to_be_visible()
    expect(dialog.get_by_role("button", name="Resume shop-frontend")).to_have_count(0)
    where = dialog.get_by_role("combobox", name="Where")
    where.focus()
    where.press("ArrowDown")
    shot(page, "b")
    for width in (1440, 390):
        page.set_viewport_size({"width": width, "height": 900 if width > 760 else 844})
        shot(page, f"b-{width}", full_page=False)
    page.set_viewport_size({"width": 1440, "height": 900})
    where.press("Escape")
    expect(dialog).to_be_visible()  # the first Esc closes only the list
    dialog.get_by_role("textbox", name="Task").fill("SHOP-7: Fix the checkout")
    expect(name_field(dialog)).to_have_value("shop-7")
    dialog.get_by_role("button", name="Start new session in Shop").click()
    expect(page).to_have_url(f"{server['url']}/sessions/shop-7/activity")
    assert state.get_session("shop-7").project == "shop"
    idle("shop-7")
    runtime.stop_session("shop-7")


def opened_with_the_recent_places_held(page: Page, server) -> tuple[Locator, Callable[[], None]]:
    """The New session window opened while the recent places are held back, and what gives
    them: a late answer, as on a loaded machine (LAD-281)."""
    held = []
    page.route("**/api/folders/recent", lambda route: held.append(route))
    log_in(page, server)
    page.get_by_role("navigation", name="Sections").get_by_role(
        "button", name="New session"
    ).click()
    dialog = page.get_by_role("dialog", name="New session")
    expect(dialog).to_be_visible()

    def give() -> None:
        while not held:  # the route's handler runs only while Playwright is called
            page.wait_for_timeout(20)
        for route in held:
            route.continue_()

    return dialog, give


def test_a_focus_moved_before_the_recent_places_come_stays(page: Page, server, repo, shot):
    """The human moved the focus to Cancel before the recent places came: Where shows the
    last place, the focus stays on Cancel and Enter closes the window."""
    stopped_session(repo)
    dialog, give = opened_with_the_recent_places_held(page, server)
    cancel = dialog.get_by_role("button", name="Cancel")
    cancel.focus()
    give()
    expect(dialog.get_by_role("combobox", name="Where")).to_have_value(repo.name)
    expect(cancel).to_be_focused()
    shot(page, "late")
    page.keyboard.press("Enter")
    expect(dialog).to_have_count(0)


def test_an_untouched_focus_goes_to_task_when_the_recent_places_come(page: Page, server, repo):
    stopped_session(repo)
    dialog, give = opened_with_the_recent_places_held(page, server)
    give()
    expect(dialog.get_by_role("combobox", name="Where")).to_have_value(repo.name)
    expect(dialog.get_by_role("textbox", name="Task")).to_be_focused()


def test_a_window_closed_before_the_recent_places_came_opens_again_on_the_last_place(
    page: Page, server, repo, shot
):
    """LAD-287: a task typed and Esc before the recent places answer; the next opening
    shows the last place once they come, the task kept, and so does the one after."""
    stopped_session(repo)
    dialog, give = opened_with_the_recent_places_held(page, server)
    where = dialog.get_by_role("combobox", name="Where")
    dialog.get_by_role("textbox", name="Task").fill("Look at the tests")
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    rail = page.get_by_role("navigation", name="Sections")
    rail.get_by_role("button", name="New session").click()
    give()
    expect(where).to_have_value(repo.name)
    expect(dialog.get_by_role("textbox", name="Task")).to_have_value("Look at the tests")
    shot(page, "again")
    page.unroute("**/api/folders/recent")
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    rail.get_by_role("button", name="New session").click()
    expect(where).to_have_value(repo.name)


def test_a_kit_that_expects_a_skill_no_kit_gives_is_refused_in_the_windows_words(
    page: Page, server, repo, shot
):
    """A start refused because kit sdlc expects skill tracker and no kit of the session
    gives it: the window's advice names no CLI option (LAD-287)."""
    folder = repo.parent / "kits" / "sdlc"
    folder.mkdir(parents=True)
    (folder / "kit.yaml").write_text("name: sdlc\nversion: 1.0.0\nexpects:\n  skills: [tracker]\n")
    agent_helpers.install_kit(folder)
    log_in(page, server)
    dialog, where = other_folder(page)
    where.fill(str(repo))
    expect(dialog).to_contain_text("✓ Ready · branch main")
    agent(dialog).select_option("fake")
    add_kit(dialog).select_option("sdlc")
    start_button(dialog).click()
    alert = dialog.get_by_role("alert")
    expect(alert).to_contain_text(
        'kit "sdlc" expects skill "tracker", which no kit of the session provides: add a kit '
        "that provides it to the session"
    )
    expect(alert).not_to_contain_text("--kit")
    shot(page, "refused")
    assert state.get_session("my-repo") is None


@pytest.fixture
def claude_cli(tmp_path, monkeypatch):
    """A stand-in of Claude Code on the server's PATH that prints a version; taken before
    `server`."""
    folder = tmp_path / "clis"
    folder.mkdir()
    script = folder / "claude"
    script.write_text("#!/bin/sh\necho 2.1.295\n")
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{folder}{os.pathsep}{os.environ['PATH']}")


def test_claude_codes_permissions_name_auto_in_words_and_list_no_alias(
    page: Page, claude_cli, server, repo, shot
):
    """Claude Code's auto mode is a row in words, its description shown once chosen, Team's
    summary in words; neither `auto` nor its other name `manual` is a row (LAD-287)."""
    log_in(page, server)
    dialog, where = other_folder(page)
    where.fill(str(repo))
    agent(dialog).select_option("claude")
    modes = dialog.locator(".mode-list .mode-title")
    expect(modes).to_have_text(
        [
            "Ask before changes (recommended)",
            "Edit files without asking",
            "Let Claude judge the risk",
            "Full access, never ask ⚠",
            "Only what your settings allow",
            "Plan only, no changes",
        ]
    )
    dialog.get_by_role("radio", name="Let Claude judge the risk").check()
    chosen = dialog.locator(".mode-list li.on")
    expect(chosen).to_contain_text(
        "Checks each action for risk, runs what it judges safe and stops the rest. Needs a "
        "plan and model with Claude Code's auto mode."
    )
    shot(page, "permissions")
    dialog.get_by_role("button", name="Hide").click()
    expect(dialog.locator(".team-sum")).to_contain_text("Permissions Claude judges the risk")
    shot(page, "team")


def test_team_opens_with_permissions_in_words(page: Page, server, repo, shot):
    log_in(page, server)
    dialog, where = other_folder(page)
    where.fill(str(repo))
    agent(dialog).select_option("fake")
    expect(dialog.get_by_role("button", name="Hide")).to_be_visible()
    shot(page, "d")
    for width in (1440, 390):
        page.set_viewport_size({"width": width, "height": 900 if width > 760 else 844})
        expect(start_button(dialog)).to_be_in_viewport(ratio=1)
        shot(page, f"d-{width}", full_page=False)


def test_a_plain_folder_is_set_up_and_started(page: Page, git_config, server, tmp_path, shot):
    """git_config before server: the server's set-up commits with the test's author."""
    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "a.txt").write_text("hello\n")
    (notes / ".env").write_text("KEY=1\n")
    log_in(page, server)
    dialog, where = other_folder(page)
    where.fill(str(notes))
    panel = dialog.locator(".setup-panel")
    expect(panel).to_contain_text(
        "Not yet set up for LADO. Starting saves 1 file (6 B) as the starting point."
    )
    expect(dialog.locator(".field-note.bad")).to_have_count(0)
    agent(dialog).select_option("fake")
    dialog.get_by_role("button", name="Hide").click()
    dialog.get_by_role("button", name="1 left out · Review").click()
    tick = dialog.get_by_role("checkbox", name="Include .env")
    expect(tick).not_to_be_checked()
    ticked, row = tick.bounding_box(), tick.locator("xpath=ancestor::li[1]").bounding_box()
    assert ticked["width"] <= 20 and ticked["height"] <= 20, ticked  # a box, not a text field
    assert 40 <= row["height"] <= 60, row  # one row of the list
    shot(page, "g")
    for width in (1440, 390):
        page.set_viewport_size({"width": width, "height": 900 if width > 760 else 844})
        shot(page, f"g-{width}", full_page=False)
        assert tick.bounding_box()["height"] <= 20, width  # the phone's 44 px fields leave it a box
    page.set_viewport_size({"width": 1440, "height": 900})
    start = dialog.get_by_role("button", name="Set up and start in notes")
    start.click()
    expect(page).to_have_url(f"{server['url']}/sessions/notes/activity", timeout=30_000)
    idle("notes")
    assert (notes / ".gitignore").read_text() == "/.env\n"
    tracked = subprocess.run(["git", "-C", str(notes), "ls-files"], capture_output=True, text=True)
    assert tracked.stdout.split() == [".gitignore", "a.txt"]
    runtime.stop_session("notes")


def test_a_refused_start_leaves_the_focus_on_the_field_and_esc_gives_it_back(
    page: Page, server, repo, shot
):
    """A name a session has is refused beside Task before the press, and the footer's link
    puts the focus on Name, never on the page's body; Esc closes the window and gives the
    focus back to its opener."""
    taken = running_session(repo)
    log_in(page, server)
    dialog, where = other_folder(page)
    where.fill(str(repo))
    agent(dialog).select_option("fake")
    name = name_field(dialog)
    name.fill(taken)
    expect(name).to_have_attribute("aria-invalid", "true")
    expect(dialog.locator(".launch-task")).to_contain_text(f"Name: a session named {taken} exists")
    expect(start_button(dialog)).to_be_disabled()
    dialog.get_by_role("button", name="choose another name").click()
    expect(name).to_be_focused()
    assert page.evaluate("document.activeElement !== document.body")
    shot(page, "refused")
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    opener = page.get_by_role("navigation", name="Sections").get_by_role(
        "button", name="New session"
    )
    expect(opener).to_be_focused()


def test_the_resume_window(page: Page, server, repo, shot):
    session = stopped_session(repo)
    log_in(page, server, f"/sessions/{session}")
    page.locator(".stopped-bar").get_by_role("button", name="Resume session").click()
    dialog = page.get_by_role("dialog", name="Resume session")
    expect(agent(dialog)).to_have_value("fake", timeout=30_000)
    dialog.get_by_role("button", name="Hide").click()
    shot(page, "h")
    for width in (1440, 390):
        page.set_viewport_size({"width": width, "height": 900 if width > 760 else 844})
        shot(page, f"h-{width}", full_page=False)
    page.set_viewport_size({"width": 1440, "height": 900})
    dialog.get_by_role("button", name="Start a new session instead").click()
    fresh = page.get_by_role("dialog", name="New session")
    expect(fresh.get_by_role("combobox", name="Where")).to_have_value(repo.name)
    expect(name_field(fresh)).to_have_value("my-repo")


def test_on_a_phone_a_folders_path_is_cut_before_its_name(page: Page, server, repo, shot):
    """Where at 390 px with a short folder name and a long path: the path (the secondary) is
    cut first, the name shows whole (change session-name-from-task, F3)."""
    page.set_viewport_size({"width": 390, "height": 844})
    log_in(page, server)
    dialog, where = other_folder(page)
    where.fill(str(repo))
    expect(dialog).to_contain_text("✓ Ready · branch main")
    name = dialog.get_by_role("combobox", name="Where")
    expect(name).to_have_value(repo.name)
    sub = dialog.locator(".place-box .place-sub")
    expect(sub).to_have_text(str(repo))
    # An input's scrollWidth does not grow with its text: measure the text by its font.
    room, text = name.evaluate(
        """async input => {
            await document.fonts.ready;
            const style = getComputedStyle(input);
            const probe = document.createElement("span");
            probe.textContent = input.value;
            probe.style.cssText = "position:absolute;visibility:hidden;white-space:pre";
            probe.style.font = style.font;
            document.body.append(probe);
            const width = probe.getBoundingClientRect().width;
            probe.remove();
            const edges = ["paddingLeft", "paddingRight", "borderLeftWidth", "borderRightWidth"];
            const pad = edges.reduce((sum, one) => sum + parseFloat(style[one]), 0);
            return [input.getBoundingClientRect().width - pad, width];
        }"""
    )
    assert text <= room, (text, room)  # a fraction of a pixel short shows an ellipsis
    assert sub.evaluate("span => span.scrollWidth > span.clientWidth")  # the path is cut
    shot(page, "folder", full_page=False)


# What the sheet's targets miss: each visible field and button of the window's body lower
# than 44 px, but Name's field on Task's label row (30 px by LAD-265's decision), the info
# buttons (a hit area of their own), a kit's × (below), the radio buttons of Permissions
# (their 44 px rows are the targets) and a link within a note's sentence (`.link-button`, such
# as Project…'s "Make one in Projects": a line of text, not a button of its own).
SHORT_TARGETS = """dialog => [...dialog.querySelectorAll(
    ".launch-body input, .launch-body select, .launch-body button")]
  .filter(el => el.getClientRects().length > 0)
  .filter(el => !el.closest(".name-inline, .info-tip, .kits-box-chip"))
  .filter(el => !el.matches(".field-note .link-button"))
  .filter(el => el.type !== "radio")
  .map(el => {
    // Where's input stands in its box: the box is the field.
    const box = (el.closest(".place-box") ?? el).getBoundingClientRect();
    const label = el.getAttribute("aria-label") || el.labels?.[0]?.textContent.trim();
    return [label || el.textContent.trim() || el.className, Math.round(box.height)];
  })
  .filter(([, height]) => height < 44)"""


@pytest.fixture
def a_project(tmp_path, monkeypatch, git_config):
    """LADO_REPOS with the project shop and its repository backend, taken before `server`."""
    monkeypatch.setenv("LADO_REPOS", str(tmp_path / "ws"))
    lado_projects.create("shop", "Shop")
    agent_helpers.init_repo(lado_projects.folder("shop") / "backend")


def test_on_a_phone_every_field_and_button_of_the_window_is_a_44_px_target(
    page: Page, a_project, server, repo, shot
):
    """Team open at 390x844, on each way of Where (capability new-session-window, "The sheet's
    fields and buttons", "A kit's ×")."""
    page.set_viewport_size({"width": 390, "height": 844})
    log_in(page, server)
    dialog, where = other_folder(page)
    where.fill(str(repo))
    expect(dialog).to_contain_text("✓ Ready · branch main")
    agent(dialog).select_option("fake")
    expect(dialog.get_by_role("combobox", name="Model")).to_be_visible()
    assert dialog.evaluate(SHORT_TARGETS) == []
    assert name_field(dialog).bounding_box()["height"] == 30
    shot(page, "targets")
    # Each way measured once it settled: its own field is there, the check's answer in.
    ways = {
        "Clone from URL…": dialog.get_by_role("textbox", name="Clone into"),
        "New empty folder…": dialog.get_by_role("textbox", name="Folder name"),
        "Project…": dialog.get_by_role("combobox", name="Project"),
    }
    for way, settled in ways.items():
        pick_place(dialog, way)
        expect(settled.first).to_be_visible()
        assert dialog.evaluate(SHORT_TARGETS) == [], way

    # A kit's ×: a 32 px look, a 44 px target; a press 5 px right of the drawn × removes the kit.
    pick_place(dialog, "Other folder…")
    chip = dialog.locator(".kits-box-chip", has_text="default")
    assert chip.bounding_box()["height"] == 32
    remove = chip.get_by_role("button", name="Remove default")
    drawn = remove.bounding_box()
    assert (drawn["width"], drawn["height"]) == (32, 32)
    # Relative to the button when pressed: Playwright waits for it to stand still and checks
    # that the press lands on it, its ::after past the drawn edge.
    remove.click(position={"x": drawn["width"] + 5, "y": drawn["height"] / 2})
    expect(chip).to_have_count(0)
    # Now `+ Add kit` offers it back.
    assert add_kit(dialog).bounding_box()["height"] == 44
    shot(page, "kit-removed")


# A listing refused by a git server's host: the note leads to Settings → Git servers.

GIT_TOKEN = "glpat-CANARY-ui-cl0n"


@pytest.fixture
def git_host(tmp_path, monkeypatch, git_config):
    """An https git server on 127.0.0.1 that wants GIT_TOKEN, its repository team/app.git
    and a certificate the server's git and API calls trust; taken before `server`."""
    from fake_git_api import make_certificate
    from fake_git_server import Server

    certificate = make_certificate(tmp_path)
    monkeypatch.setenv("GIT_SSL_CAINFO", str(certificate[0]))
    monkeypatch.setenv("SSL_CERT_FILE", str(certificate[0]))
    host = Server(tmp_path / "git-host", GIT_TOKEN, certificate)
    url = host.repository("team/app.git", agent_helpers.init_repo(tmp_path / "seed"))
    yield host, url
    host.close()


def clone_url(page: Page, server, url: str) -> Locator:
    log_in(page, server)
    dialog = new_session(page)
    pick_place(dialog, "Clone from URL…")
    dialog.get_by_role("textbox", name="Repository URL").fill(url)
    return dialog


def test_a_saved_servers_refused_token_leads_to_its_check(
    page: Page, git_host, tmp_path, request, shot
):
    from lado import git_kinds, git_servers

    host, url = git_host
    at = git_servers.address(host.url)
    git_servers.save(at, git_servers.Checked(git_kinds.by_name("gitlab"), "ivan"), "glpat-WRONG-1")
    server = request.getfixturevalue("server")
    dialog = clone_url(page, server, url)
    note = dialog.locator(".field-note.bad")
    expect(note).to_contain_text(f"refused the token of the git server {host.url}")
    expect(note).to_contain_text(
        "Check this git server; if its token expired or was revoked, replace it there."
    )
    expect(note.get_by_role("button", name="Copy command")).to_have_count(0)
    link = note.get_by_role("link", name=f"Check {at.key} (opens a new tab)")
    expect(link).to_have_text(f"Check {at.key} ↗")
    shot(page, "clone-check-note")
    with page.context.expect_page() as opened:
        link.click()
    settings = opened.value
    expect(settings).to_have_url(re.compile(r"/settings/git-servers$"))
    panel = settings.get_by_role("region", name="Git servers")
    expect(panel.get_by_role("button", name=host.url, exact=True)).to_have_attribute(
        "aria-expanded", "true"
    )
    expect(panel).to_contain_text("GitLab refused the token: it expired or was revoked.")
    shot(settings, "settings-opened-to-check")
    # The window stays as it was in its own tab.
    expect(dialog.get_by_role("textbox", name="Repository URL")).to_have_value(url)


def test_an_unsaved_host_asking_for_a_login_leads_to_add(page: Page, git_host, server, shot):
    host, url = git_host
    dialog = clone_url(page, server, url)
    note = dialog.locator(".field-note.bad")
    key = host.url.removeprefix("https://")
    expect(note).to_contain_text(f"{key.split(':')[0]} asks for a login")
    expect(note).to_contain_text(
        f"Add {key} as a git server with a token: LADO and its agents then sign in to it."
    )
    link = note.get_by_role("link", name="Add git server (opens a new tab)")
    shot(page, "clone-add-note")
    with page.context.expect_page() as opened:
        link.click()
    settings = opened.value
    expect(settings).to_have_url(re.compile(r"/settings/git-servers$"))
    panel = settings.get_by_role("region", name="Git servers")
    expect(panel.get_by_role("textbox", name="Address")).to_have_value(host.url)
    expect(panel.get_by_role("textbox", name="Token")).to_be_focused()
    shot(settings, "settings-opened-to-add")


def test_in_the_container_an_ssh_address_leads_to_add(
    page: Page, git_config, tmp_path, monkeypatch, request, shot
):
    """LADO's container has no ssh: an ssh that refuses every key, as there, on the
    server's PATH, and the server started with the container's mark."""
    folder = tmp_path / "ssh-bin"
    folder.mkdir()
    ssh = folder / "ssh"
    ssh.write_text(
        "#!/bin/sh\necho 'git@github.com: Permission denied (publickey).' >&2\nexit 255\n"
    )
    ssh.chmod(0o755)
    monkeypatch.setenv("PATH", f"{folder}:{os.environ['PATH']}")
    monkeypatch.setenv("LADO_CONTAINER", "1")
    server = request.getfixturevalue("server")
    url = "git@github.com:acme/app.git"
    dialog = clone_url(page, server, url)
    note = dialog.locator(".field-note.bad")
    expect(note).to_contain_text("LADO's container has no ssh key for github.com")
    expect(note).to_contain_text(
        "Add github.com as a git server with a token: its git@ addresses then go over https too."
    )
    link = note.get_by_role("link", name="Add git server (opens a new tab)")
    expect(link).to_have_text("Add git server ↗")
    shot(page, "clone-container-ssh-note")
    with page.context.expect_page() as opened:
        link.click()
    settings = opened.value
    expect(settings).to_have_url(re.compile(r"/settings/git-servers$"))
    panel = settings.get_by_role("region", name="Git servers")
    expect(panel.get_by_role("textbox", name="Address")).to_have_value("https://github.com")
