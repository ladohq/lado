"""Artifacts in a browser (docs/design/ui.md, Artifacts): the session's Artifacts tab and an
artifact's page, a gate's chip that opens the attached record in a panel and says when the
artifact changed since, an HTML artifact that runs sandboxed (in its frame and in a tab of
its own), any other record alone in a tab of its own in the UI's theme, and the panel on a
phone's screen."""

import base64
import uuid

import agent_helpers
import pytest
from playwright.sync_api import Page, expect
from test_main_screen import goto_live, log_in, running_session

from lado import artifacts, loop, runs, runtime, state
from lado.providers import base

pytestmark = pytest.mark.ui

SHIP = """\
name: ship
description: the supervisor designs it, the human approves it
start: design
states:
  design: {agent: supervisor, do: sleep 0, outcomes: {ready: check}}
  check:
    gate: approval
    ask: Approve the design?
    outcomes: {approved: end, rejected: design}
  end: {end: true}
"""

# A 1x1 PNG.
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)

# A page whose script tries to reach the UI: its parent's document and the API with the
# human's cookie. It writes what it got into itself.
PROBE = """\
<!doctype html><html><body>
<h1>Probe</h1>
<p id="doc">waiting</p><p id="api">waiting</p>
<script>
try { document.getElementById("doc").textContent = "read " + parent.document.title; }
catch (e) { document.getElementById("doc").textContent = "blocked"; }
fetch("/api/sessions", { credentials: "include" })
  .then((answer) => answer.text().then((text) => {
    document.getElementById("api").textContent = "read " + answer.status + " " + text.slice(0, 40);
  }))
  .catch(() => { document.getElementById("api").textContent = "blocked"; });
</script>
</body></html>
"""


@pytest.fixture(autouse=True)
def wide(page: Page):
    page.set_viewport_size({"width": 1280, "height": 900})


def designed_session(repo, tmp_path) -> str:
    """A running session of the fake agent with run ship/x waiting at gate "check": its
    design note carries ship/x/design; the session has a plan, ship/x a screenshot and
    run ship/y a mockup too."""
    kit = repo.parent / "kits" / "uiflow"
    (kit / "flows").mkdir(parents=True, exist_ok=True)
    (kit / "kit.yaml").write_text("name: uiflow\nversion: 1.0.0\n")
    (kit / "flows" / "ship.yaml").write_text(SHIP)
    agent_helpers.install_kit(kit)
    session = f"ui-{uuid.uuid4().hex[:6]}"
    runtime.start_session(str(repo), session, None, "fake", ["default", "uiflow"])
    agent_helpers.wait_for(
        lambda: state.get_agent(session, "supervisor").status == state.IDLE, "idle", session
    )
    agent_helpers.wait_for(lambda: loop.running(session), "the session loop", session)
    runs.start(session, "ship", "Add a login page", name="x")
    runs.start(session, "ship", "Add a logout page", name="y")
    write = lambda name, **given: artifacts.write(session, "supervisor", name, **given)  # noqa: E731
    write("plan", content="# Plan of the week\n\nLogin, then logout.", title="Plan of the week")
    # A file of the supervisor's own temporary folder: write_artifact takes no other.
    shot = base.recorded_temp_dir(state.get_agent(session, "supervisor")) / "shot.png"
    shot.write_bytes(PNG)
    write("ship/x/shot.png", file=str(shot), title="The login form")
    write("ship/y/mockup.html", content="<h1>Logout</h1>", title="Logout mockup")
    write("ship/x/design", content="# Design v1\n\nOne form.", title="Login design")
    runs.advance(session, "supervisor", "ship/x", "ready", "the design", attached=["ship/x/design"])
    return session


def test_the_tab_filters_finds_and_opens_an_artifacts_page(
    page: Page, server, repo, tmp_path, shot
):
    session = designed_session(repo, tmp_path)
    log_in(page, server)
    page.goto(f"{server['url']}/sessions/{session}/artifacts")
    page.get_by_role("button", name="Collapse terminals").click()
    table = page.get_by_role("table", name="Artifacts")
    names = table.locator("tbody .full-name")
    expect(names).to_have_text(["ship/x/design", "ship/y/mockup.html", "ship/x/shot.png", "plan"])
    shot(page, "all")
    page.get_by_role("combobox", name="Scope").select_option("ship/x")
    expect(names).to_have_text(["design", "shot.png"])
    page.get_by_role("button", name="Images").click()
    expect(names).to_have_text(["shot.png"])
    page.get_by_role("combobox", name="Scope").select_option("*")
    page.get_by_role("button", name="All types").click()
    page.get_by_role("searchbox", name="Find an artifact").fill("week")
    expect(names).to_have_text(["plan"])
    shot(page, "found")
    page.get_by_role("searchbox", name="Find an artifact").fill("")
    table.get_by_role("row").filter(has_text="ship/x/shot.png").click()
    page.get_by_role("dialog", name="Artifact ship/x/shot.png").get_by_role(
        "link", name="Full page"
    ).click()
    expect(page.get_by_role("img", name="The login form")).to_be_visible()
    shot(page, "image")
    page.get_by_role("link", name="← Artifacts").click()
    expect(page).to_have_url(f"{server['url']}/sessions/{session}/artifacts")
    expect(names).to_have_count(4)


def test_the_tab_counts_the_artifacts_and_a_row_opens_one_in_the_panel(
    page: Page, server, repo, tmp_path, shot
):
    session = designed_session(repo, tmp_path)
    log_in(page, server)
    page.goto(f"{server['url']}/sessions/{session}/artifacts")
    page.get_by_role("button", name="Collapse terminals").click()
    tabs = page.get_by_role("navigation", name="Session sections")
    expect(tabs.get_by_role("link", name="Artifacts · 4")).to_be_visible()
    table = page.get_by_role("table", name="Artifacts")
    page.get_by_role("searchbox", name="Find an artifact").fill("login")
    names = table.locator("tbody .full-name")
    expect(names).to_have_text(["ship/x/design", "ship/x/shot.png"])
    shot(page, "count")
    table.get_by_role("row").filter(has_text="ship/x/design").click()
    panel = page.get_by_role("dialog", name="Artifact ship/x/design")
    expect(panel.get_by_role("heading", name="Design v1")).to_be_visible()
    assert page.url.startswith(f"{server['url']}/sessions/{session}/artifacts?view=")
    expect(table).to_be_visible()
    shot(page, "panel")
    page.keyboard.press("Escape")
    expect(panel).to_have_count(0)
    expect(page).to_have_url(f"{server['url']}/sessions/{session}/artifacts")
    expect(names).to_have_text(["ship/x/design", "ship/x/shot.png"])
    expect(table.get_by_role("link", name="ship/x/design")).to_be_focused()
    artifacts.write(session, "supervisor", "notes", content="more", title="More notes")
    expect(tabs.get_by_role("link", name="Artifacts · 5")).to_be_visible()


def many_artifacts(session: str) -> None:
    """115 artifacts: the session's, those of ship/x (open) and of ship/y (ended)."""
    write = lambda name: artifacts.write(session, "supervisor", name, content="x", title="T")  # noqa: E731
    for at in range(35):
        write(f"ship/y/old-{at}")
    for at in range(35):
        write(f"note-{at}")
    for at in range(41):
        write(f"ship/x/part-{at}")
    runs.cancel(session, "ship/y", "no longer needed")


def group(page: Page, name: str):
    return page.get_by_role("button", name=name, exact=False).and_(page.locator(".group-fold"))


@pytest.mark.parametrize("width", [390, 768, 1024, 1440])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_a_session_of_115_artifacts_reads_at_every_width(
    page: Page, server, repo, tmp_path, shot, width, theme
):
    session = designed_session(repo, tmp_path)
    many_artifacts(session)
    page.set_viewport_size({"width": width, "height": 844})
    log_in(page, server)
    page.evaluate("theme => localStorage.setItem('lado.theme', theme)", theme)
    page.goto(f"{server['url']}/sessions/{session}/artifacts")
    tab = page.get_by_role("region", name="Artifacts")
    expect(tab.locator(".group-fold")).to_have_count(3)
    expect(tab.locator(".group-name")).to_have_text(["Session", "ship/x", "ship/y"])
    expect(group(tab, "ship/y")).to_have_attribute("aria-expanded", "false")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    shot(page, f"groups-{width}-{theme}")


@pytest.mark.parametrize("width", [390, 768, 1024, 1440])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_session_screens_changed_hold_at_every_width(
    page: Page, server, repo, tmp_path, shot, width, theme
):
    """The panel, the run's rows and event, the Stop popover and the empty tabs: nothing
    scrolls the page sideways, at four widths in both themes (LAD-198)."""
    session = designed_session(repo, tmp_path)
    empty = running_session(repo)
    page.set_viewport_size({"width": width, "height": 844})
    log_in(page, server)
    page.evaluate("theme => localStorage.setItem('lado.theme', theme)", theme)

    def fits(name: str) -> None:
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), name
        shot(page, f"{name}-{width}-{theme}", full_page=False)

    goto_live(page, f"{server['url']}/sessions/{session}/flows")
    expect(page.get_by_role("link", name="ship/x")).to_be_visible()
    expect(page.locator(".run-task-line").first).to_have_text("Add a login page")
    fits("runs")
    page.get_by_role("link", name="ship/x").click()
    page.get_by_role("button", name="Open all").click()
    took = page.locator(".feed-took").first
    expect(took).to_contain_text("Step took")
    line = took.locator("xpath=preceding-sibling::*[contains(@class, 'feed-line')]").bounding_box()
    box = took.bounding_box()
    assert line is not None and box is not None
    assert box["y"] >= line["y"] + line["height"], (box, line)  # under its line, not beside it
    fits("event")

    goto_live(page, f"{server['url']}/sessions/{session}/artifacts")
    page.locator(".artifact-link").filter(has_text="design").click()
    panel = page.get_by_role("dialog", name="Artifact ship/x/design")
    expect(panel.get_by_role("heading", name="Design v1")).to_be_visible()
    expect(panel.locator(".pill")).to_have_text("step design")
    fits("panel")
    page.keyboard.press("Escape")

    page.get_by_role("button", name="Stop session…").click()
    asked = page.get_by_role("dialog", name=f'Stop session "{session}"?')
    why = asked.locator(".stop-forget-why")
    expect(why).to_be_visible()
    assert why.evaluate("line => line.scrollWidth <= line.clientWidth")  # wrapped, not cut
    expect(asked.get_by_role("button", name="Stop and forget")).to_have_count(0)
    fits("stop")
    page.keyboard.press("Escape")

    goto_live(page, f"{server['url']}/sessions/{empty}/flows")
    expect(page.get_by_text("No flow runs yet")).to_be_visible()
    fits("no-runs")
    goto_live(page, f"{server['url']}/sessions/{empty}/artifacts")
    expect(page.get_by_text("No artifacts yet")).to_be_visible()
    fits("no-artifacts")


@pytest.mark.parametrize("width", [390, 1000])
def test_a_long_runs_name_leaves_the_tools_in_the_column_and_the_artifacts_name_in_sight(
    page: Page, server, repo, tmp_path, shot, width
):
    session = designed_session(repo, tmp_path)
    long_run = "design-system-migration-long-flow-lad-204-tokens-and-notices-across-all-screens"
    runs.start(session, "ship", "Migrate the tokens", name=long_run)
    artifacts.write(session, "supervisor", f"ship/{long_run}/report-12", "x", title="The report")
    page.set_viewport_size({"width": width, "height": 844})
    log_in(page, server)
    page.goto(f"{server['url']}/sessions/{session}/artifacts")
    tab = page.get_by_role("region", name="Artifacts")
    scope = page.get_by_role("combobox", name="Scope")
    expect(scope).to_be_visible()
    column = tab.bounding_box()
    box = scope.bounding_box()
    assert column is not None and box is not None
    assert box["x"] + box["width"] <= column["x"] + column["width"], (box, column)
    find = page.get_by_role("searchbox", name="Find an artifact").bounding_box()
    assert find is not None and find["y"] == box["y"], (find, box)  # one line, as the mockup

    # The run's part gives way, not the artifact's name: the name stays inside the row.
    row = tab.locator(".artifact-item").filter(has_text="report-12")
    expect(row).to_be_visible()
    fits = row.evaluate(
        """item => {
          const line = item.querySelector(".artifact-item-line");
          const text = document.createRange();
          text.selectNode(item.querySelector(".full-name").lastChild);
          return text.getBoundingClientRect().right <= line.getBoundingClientRect().right;
        }"""
    )
    assert fits
    shot(page, "flat", full_page=False)

    # One scope picked: the filter says the run, the row its bare name.
    scope.select_option(f"ship/{long_run}")
    expect(tab.locator(".artifact-item .full-name")).to_have_text(["report-12"])


def test_a_narrow_column_lists_rows_of_48_px_that_open_by_keyboard(
    page: Page, server, repo, tmp_path, shot
):
    session = designed_session(repo, tmp_path)
    many_artifacts(session)
    page.set_viewport_size({"width": 1000, "height": 844})
    log_in(page, server)
    page.goto(f"{server['url']}/sessions/{session}/artifacts")
    tab = page.get_by_role("region", name="Artifacts")
    width = tab.evaluate("element => element.clientWidth")
    assert width < 720, width
    row = tab.locator(".artifact-item").first
    expect(row).to_be_visible()
    box = row.bounding_box()
    assert box is not None and 44 <= box["height"] <= 52, box

    # Folds stay through a reload, and the keyboard folds.
    fold = group(tab, "ship/y")
    fold.focus()
    page.keyboard.press("Enter")
    expect(fold).to_have_attribute("aria-expanded", "true")
    page.reload()
    expect(fold).to_have_attribute("aria-expanded", "true")

    # A search opens what holds the match; the fold is off meanwhile.
    fold.focus()
    page.keyboard.press("Space")
    expect(fold).to_have_attribute("aria-expanded", "false")
    page.get_by_role("searchbox", name="Find an artifact").fill("old-7")
    expect(fold).to_have_attribute("aria-expanded", "true")
    expect(fold).to_be_disabled()
    page.get_by_role("searchbox", name="Find an artifact").fill("")

    # A row opens by Enter and gives the focus back when the panel closes.
    link = tab.locator(".artifact-item .artifact-link").first
    link.focus()
    page.keyboard.press("Enter")
    panel = page.get_by_role("dialog", name="Artifact note-34")  # Session's group comes first
    expect(panel).to_be_visible()
    page.keyboard.press("Escape")
    expect(panel).to_have_count(0)
    expect(link).to_be_focused()
    shot(page, "narrow-list")


def test_a_gates_chip_opens_the_attached_record_and_says_when_it_changed(
    page: Page, server, repo, tmp_path, shot
):
    session = designed_session(repo, tmp_path)
    log_in(page, server)
    page.goto(f"{server['url']}/sessions/{session}")
    card = page.get_by_role("region", name=f"What waits for you in {session}").get_by_role(
        "tabpanel"
    )
    chip = card.get_by_role("button", name="Open artifact ship/x/design")
    expect(chip).to_contain_text("design")
    chip.click()
    panel = page.get_by_role("dialog", name="Artifact ship/x/design")
    expect(panel.get_by_role("heading", name="Design v1")).to_be_visible()
    shot(page, "panel")
    artifacts.write(
        session, "supervisor", "ship/x/design", content="# Design v2", summary="two forms"
    )
    expect(panel.get_by_role("status").filter(has_text="changed since")).to_contain_text(
        "two forms"
    )
    expect(card.get_by_role("button", name="Open latest ship/x/design")).to_be_visible()
    shot(page, "changed")
    panel.get_by_role("button", name="Open latest").click()
    expect(panel.get_by_role("heading", name="Design v2")).to_be_visible()
    page.keyboard.press("Escape")
    expect(panel).to_have_count(0)


def test_an_html_artifact_runs_sandboxed_and_never_reaches_the_ui(
    page: Page, server, repo, tmp_path, shot
):
    session = designed_session(repo, tmp_path)
    probe = artifacts.write(session, "supervisor", "probe.html", content=PROBE)
    log_in(page, server)
    page.goto(f"{server['url']}/sessions/{session}/artifacts/{probe.artifact.id}")
    frame = page.frame_locator("iframe[title='probe.html']")
    expect(frame.get_by_role("heading", name="Probe")).to_be_visible()  # its script ran
    expect(frame.locator("#doc")).to_have_text("blocked")
    expect(frame.locator("#api")).not_to_have_text("waiting")
    expect(frame.locator("#api")).not_to_contain_text("read 200")
    shot(page, "frame")
    # A tab of its own: only the server's sandbox keeps it from the human's cookie.
    content = f"{server['url']}/api/sessions/{session}/records/{probe.record.id}/content"
    tab = page.context.new_page()
    tab.goto(content)
    expect(tab.locator("#api")).not_to_have_text("waiting")
    expect(tab.locator("#api")).not_to_contain_text("read 200")
    shot(tab, "tab")
    # The same request from the UI itself is read: the cookie is good.
    status = page.evaluate("fetch('/api/sessions').then((answer) => answer.status)")
    assert status == 200


def panel_width(page: Page) -> float:
    box = page.get_by_role("dialog").bounding_box()
    assert box is not None
    return box["width"]


def test_the_panels_edge_sets_its_width_which_survives_a_reload_and_expand_fills_the_room(
    page: Page, server, repo, tmp_path, shot
):
    session = designed_session(repo, tmp_path)
    log_in(page, server)
    page.goto(f"{server['url']}/sessions/{session}")
    page.get_by_role("button", name="Open artifact ship/x/design").click()
    panel = page.get_by_role("dialog", name="Artifact ship/x/design")
    expect(panel.get_by_role("heading", name="Design v1")).to_be_visible()
    assert panel_width(page) == 620
    edge = panel.get_by_role("separator", name="Artifact panel width")
    page.mouse.move(0, 0)
    shot(page, "grip")
    box = edge.bounding_box()
    assert box is not None
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    shot(page, "grip-hover")
    page.mouse.down()
    page.mouse.move(x - 150, y, steps=5)
    page.mouse.move(x - 300, y, steps=5)
    page.mouse.up()
    assert panel_width(page) == 920
    page.reload()
    expect(panel.get_by_role("heading", name="Design v1")).to_be_visible()
    assert panel_width(page) == 920
    panel.get_by_role("button", name="Expand").click()
    expect(panel.get_by_role("button", name="Restore width")).to_be_visible()
    page.wait_for_function("document.querySelector('[role=dialog]').offsetWidth === 1280 - 64")
    shot(page, "expanded")
    panel.get_by_role("button", name="Restore width").click()
    page.wait_for_function("document.querySelector('[role=dialog]').offsetWidth === 920")


def test_a_drag_over_an_html_artifact_still_resizes_and_ends_on_release(
    page: Page, server, repo, tmp_path, shot
):
    session = designed_session(repo, tmp_path)
    mockup = artifacts.find(session, "ship/y/mockup.html")[1]
    log_in(page, server)
    page.goto(f"{server['url']}/sessions/{session}?view={mockup.id}")
    panel = page.get_by_role("dialog", name="Artifact ship/y/mockup.html")
    frame = panel.locator("iframe")
    expect(page.frame_locator("iframe").get_by_role("heading", name="Logout")).to_be_visible()
    edge = panel.get_by_role("separator", name="Artifact panel width")
    box, inside = edge.bounding_box(), frame.bounding_box()
    assert box is not None and inside is not None
    x, y = box["x"] + box["width"] / 2, inside["y"] + inside["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 100, y, steps=10)  # the frame is under the pointer now
    page.mouse.move(x + 200, y, steps=10)
    assert panel_width(page) == 420
    page.mouse.up()
    expect(edge).not_to_have_attribute("data-dragging", "true")
    page.mouse.move(x, y, steps=10)
    assert panel_width(page) == 420  # let go: the pointer moves nothing


def test_a_700_px_window_shows_the_panels_edge(page: Page, server, repo, tmp_path, shot):
    session = designed_session(repo, tmp_path)
    page.set_viewport_size({"width": 700, "height": 844})
    log_in(page, server)
    page.goto(f"{server['url']}/sessions/{session}")
    page.get_by_role("button", name="Open artifact ship/x/design").click()
    panel = page.get_by_role("dialog", name="Artifact ship/x/design")
    expect(panel.get_by_role("heading", name="Design v1")).to_be_visible()
    expect(panel.get_by_role("separator", name="Artifact panel width")).to_be_visible()
    expect(panel.get_by_role("button", name="Expand")).to_be_visible()
    assert panel_width(page) == 620
    shot(page, "narrow")


@pytest.mark.parametrize(
    "width, wanted",
    [
        (
            1280,
            [
                "Open in Artifacts tab",
                "Open in new tab",
                "Download",
                "Copy link",
                "Expand",
                "Close",
            ],
        ),
        (390, ["Download", "Copy link", "More actions", "Close"]),
    ],
    ids=["wide", "phone"],
)
def test_the_panels_buttons_share_one_row_in_its_top_bar(
    page: Page, server, repo, tmp_path, shot, width, wanted
):
    session = designed_session(repo, tmp_path)
    page.set_viewport_size({"width": width, "height": 844})
    log_in(page, server)
    page.goto(f"{server['url']}/sessions/{session}")
    page.get_by_role("button", name="Open artifact ship/x/design").click()
    panel = page.get_by_role("dialog", name="Artifact ship/x/design")
    expect(panel.get_by_role("heading", name="Design v1")).to_be_visible()
    bar = panel.locator(".panel-top")
    buttons = bar.locator("a, button")
    expect(buttons).to_have_count(len(wanted))
    names = [one.get_attribute("aria-label") or one.inner_text().strip() for one in buttons.all()]
    assert names == wanted
    centres = []
    for one in buttons.all():
        box = one.bounding_box()
        assert box is not None and box["x"] >= 0 and box["x"] + box["width"] <= width, box
        centres.append(box["y"] + box["height"] / 2)
    assert max(centres) - min(centres) <= 2, centres
    expect(panel.locator(".artifact-head").get_by_role("link")).to_have_count(0)
    expect(panel.locator(".artifact-head").get_by_role("button")).to_have_count(0)
    page.mouse.move(0, 0)
    shot(page, f"bar-{width}")


def test_on_a_phone_the_panel_takes_the_screen(page: Page, server, repo, tmp_path, shot):
    session = designed_session(repo, tmp_path)
    page.set_viewport_size({"width": 390, "height": 844})
    log_in(page, server)
    page.goto(f"{server['url']}/sessions/{session}")
    page.get_by_role("button", name="Open artifact ship/x/design").click()
    panel = page.get_by_role("dialog", name="Artifact ship/x/design")
    expect(panel.get_by_role("heading", name="Design v1")).to_be_visible()
    box = panel.bounding_box()
    assert box is not None and (box["x"], box["width"]) == (0, 390)
    expect(panel.get_by_role("separator")).to_have_count(0)
    expect(panel.get_by_role("button", name="Expand")).to_have_count(0)
    shot(page, "phone")
    more = panel.get_by_role("button", name="More actions")
    more.focus()
    page.keyboard.press("Enter")
    menu = page.get_by_role("menu", name="More actions")
    items = menu.get_by_role("menuitem")
    expect(items).to_have_text(["Open in new tab", "Open in Artifacts tab"])
    box = menu.bounding_box()
    assert box is not None and box["x"] >= 0 and box["x"] + box["width"] <= 390, box
    shot(page, "phone-menu")
    page.keyboard.press("Escape")
    expect(menu).to_have_count(0)
    expect(more).to_be_focused()
    expect(panel).to_be_visible()
    more.click()
    menu.get_by_role("menuitem", name="Open in Artifacts tab").click()
    expect(page).to_have_url(
        f"{server['url']}/sessions/{session}/artifacts/"
        f"{artifacts.find(session, 'ship/x/design')[0].id}"
        f"?record={artifacts.find(session, 'ship/x/design')[1].id}"
    )


LONG_NAME = "VeryLongFileName" * 4  # no hyphen, no space: no place to break but `anywhere`
TODO = "rename it and check it again " * 4
# A few columns of prose and an unbroken path: it fits its frame, its cells wrapping.
PROSE = "| finding | where | what to do |\n| :--- | :---: | ---: |\n" + "".join(
    f"| finding {i} | web/src/{LONG_NAME}{i}.tsx | {TODO} |\n" for i in range(3)
)
# More columns than fit even wrapped: it scrolls in its own frame.
MANY = (
    "| " + " | ".join(f"column {i}" for i in range(14)) + " |\n"
    "|" + " --- |" * 14 + "\n"
    "| " + " | ".join(f"value of column {i}" for i in range(14)) + " |\n"
)
TABLES = f"# Review\n\n{PROSE}\nAnd the matrix:\n\n{MANY}"

# Per .md-table frame in `root`: its widths, the widest word of its cells against the
# cell's own width (a word that sticks out was not wrapped), and each element between the
# frame and `stop` that scrolls sideways (none may: only the frame does).
MEASURE_TABLES = """(root, stop) => [...root.querySelectorAll(".md-table")].map((frame) => {
  const sideways = [];
  for (let one = frame.parentElement; one && one !== document.body; one = one.parentElement) {
    if (one.scrollWidth > one.clientWidth) sideways.push(one.className || one.tagName);
    if (one.matches(stop)) break;
  }
  const sticking = [...frame.querySelectorAll("th, td")].filter((cell) => {
    const range = document.createRange();
    range.selectNodeContents(cell);
    return [...range.getClientRects()].some(
      (rect) => rect.right > cell.getBoundingClientRect().right + 0.5
    );
  }).length;
  const head = getComputedStyle(frame.querySelector("thead th"));
  // The narrowest column's width, padding included, in ems of its cells.
  const narrowest = Math.min(...[...frame.querySelectorAll("thead th")].map(
    (cell) => cell.getBoundingClientRect().width / parseFloat(getComputedStyle(cell).fontSize)
  ));
  return {
    narrowest,
    scroll: frame.scrollWidth,
    client: frame.clientWidth,
    sideways,
    sticking,
    headWrap: head.whiteSpace,
    headLook: [head.backgroundColor, head.fontWeight, head.padding, head.borderBottomWidth],
  };
})"""


@pytest.mark.parametrize("width", [1280, 390])
def test_a_table_wraps_its_cells_and_one_too_wide_scrolls_in_its_frame(
    page: Page, server, repo, tmp_path, shot, width
):
    session = designed_session(repo, tmp_path)
    artifacts.write(session, "supervisor", "ship/x/design", content=TABLES, summary="tables")
    page.set_viewport_size({"width": width, "height": 900})
    log_in(page, server)
    page.goto(f"{server['url']}/sessions/{session}")
    page.get_by_role("button", name="Open artifact ship/x/design").click()
    panel = page.get_by_role("dialog", name="Artifact ship/x/design")
    panel.get_by_role("button", name="Open latest").click()
    frames = panel.locator(".md-table")
    expect(frames.first.get_by_role("columnheader")).to_have_text(
        ["finding", "where", "what to do"]
    )
    expect(frames.first.get_by_role("row")).to_have_count(4)
    prose, many = panel.evaluate(MEASURE_TABLES, "[role=dialog]")
    assert prose["scroll"] <= prose["client"], prose  # it fits: no sideways scroll
    assert prose["sticking"] == 0, prose  # every cell's text, the path too, wraps inside it
    assert prose["headWrap"] != "nowrap", prose  # the head wraps by words too
    background, weight, padding, border = prose["headLook"]  # and keeps its look
    assert (weight, padding, border) == ("600", "6px 10px", "1px"), prose
    assert background != "rgba(0, 0, 0, 0)", prose
    assert many["scroll"] > many["client"], many  # too many columns: it scrolls in its frame,
    assert many["narrowest"] >= 6.95, many  # each column kept at its minimum, 7em
    assert prose["sideways"] == many["sideways"] == [], (prose, many)  # and nothing around
    for theme in ("light", "dark"):
        page.emulate_media(color_scheme=theme)
        frames.first.scroll_into_view_if_needed()
        shot(page, f"{theme}-prose")
        frames.last.scroll_into_view_if_needed()
        shot(page, f"{theme}-many")
    page.emulate_media(color_scheme="light")


def test_copy_link_copies_without_the_clipboard_api(page: Page, server, repo, tmp_path, shot):
    # Over http from another machine there is no Clipboard API: the legacy copy copies.
    session = designed_session(repo, tmp_path)
    log_in(page, server)
    page.goto(f"{server['url']}/sessions/{session}")
    page.context.grant_permissions(["clipboard-read", "clipboard-write"], origin=server["url"])
    page.evaluate("navigator.clipboard.writeText('stale')")
    page.evaluate(
        "Object.defineProperty(navigator, 'clipboard', {value: undefined, configurable: true})"
    )
    page.get_by_role("button", name="Open artifact ship/x/design").click()
    panel = page.get_by_role("dialog", name="Artifact ship/x/design")
    copy = panel.get_by_role("button", name="Copy link")
    copy.click()
    expect(panel.get_by_role("status")).to_have_text("Link copied")
    expect(page.get_by_role("dialog", name="Link to ship/x/design")).to_have_count(0)
    expect(copy).to_be_focused()
    assert page.evaluate("document.querySelectorAll('body > textarea').length") == 0
    shot(page)
    page.evaluate("delete navigator.clipboard")  # the API again, to read what was copied
    design = artifacts.find(session, "ship/x/design")[0].id
    assert page.evaluate("navigator.clipboard.readText()") == (
        f"{server['url']}/sessions/{session}/artifacts/{design}"
    )


@pytest.mark.parametrize("width", [1280, 390])
def test_the_link_to_copy_by_hand_stays_inside_the_window(
    page: Page, server, repo, tmp_path, shot, width
):
    # Copy link sits in the panel's top bar; when no copy works (no Clipboard API and a
    # refused legacy copy) its field opens below it, kept 8px inside the window.
    session = designed_session(repo, tmp_path)
    page.set_viewport_size({"width": width, "height": 844})
    log_in(page, server)
    page.goto(f"{server['url']}/sessions/{session}")
    page.evaluate(
        """() => {
          Object.defineProperty(navigator, 'clipboard', {value: undefined});
          document.execCommand = () => false;
        }"""
    )
    page.get_by_role("button", name="Open artifact ship/x/design").click()
    panel = page.get_by_role("dialog", name="Artifact ship/x/design")
    panel.get_by_role("button", name="Copy link").click()
    field = page.get_by_role("dialog", name="Link to ship/x/design")
    expect(field.get_by_role("textbox", name="Link")).to_be_focused()
    expect(field.get_by_text("Press ⌘C / Ctrl+C to copy")).to_be_visible()
    box = field.bounding_box()
    assert box is not None
    assert box["x"] >= 8 and box["x"] + box["width"] <= width - 8, box
    shot(page, f"copy-field-{width}")


def test_open_in_new_tab_shows_the_record_alone_in_the_uis_theme(
    page: Page, server, repo, tmp_path, shot
):
    session = designed_session(repo, tmp_path)
    log_in(page, server)
    page.goto(f"{server['url']}/sessions/{session}")
    page.get_by_role("button", name="Open artifact ship/x/design").click()
    panel = page.get_by_role("dialog", name="Artifact ship/x/design")
    expect(panel.get_by_role("heading", name="Design v1")).to_be_visible()
    with page.context.expect_page() as opened:
        panel.get_by_role("link", name="Open in new tab").click()
    tab = opened.value
    record = artifacts.find(session, "ship/x/design")[1].id
    expect(tab).to_have_url(f"{server['url']}/view/{session}/{record}")
    expect(tab.get_by_role("heading", name="Design v1")).to_be_visible()
    expect(tab).to_have_title("ship/x/design")
    for chrome in [".rail", ".topbar", ".artifact-head", ".artifact-meta"]:
        expect(tab.locator(chrome)).to_have_count(0)
    expect(tab.get_by_text("supervisor")).to_have_count(0)
    assert tab.evaluate("document.documentElement.dataset.theme") is None
    light = tab.evaluate("getComputedStyle(document.body).backgroundColor")
    shot(tab, "markdown-light")

    # The UI's stored theme reaches the tab.
    tab.evaluate("localStorage.setItem('lado.theme', 'dark')")
    tab.reload()
    expect(tab.get_by_role("heading", name="Design v1")).to_be_visible()
    assert tab.evaluate("document.documentElement.dataset.theme") == "dark"
    assert tab.evaluate("getComputedStyle(document.body).backgroundColor") not in (light, "")
    shot(tab, "markdown-dark")

    # An image alone, fitted to the tab.
    image = artifacts.find(session, "ship/x/shot.png")[1].id
    tab.goto(f"{server['url']}/view/{session}/{image}")
    expect(tab.get_by_role("img", name="The login form")).to_be_visible()
    expect(tab).to_have_title("ship/x/shot.png")
    expect(tab.locator(".rail")).to_have_count(0)
    shot(tab, "image-dark")

    # Text with its line numbers over the tab's width, and a Markdown table in light.
    tool = artifacts.write(session, "supervisor", "ship/x/tool.py", content="a = 1\nb = 2\n")
    tab.goto(f"{server['url']}/view/{session}/{tool.record.id}")
    code = tab.get_by_role("table", name="ship/x/tool.py")
    expect(code.locator(".line-number")).to_have_text(["1", "2"])
    shot(tab, "text-dark")
    tab.evaluate("localStorage.setItem('lado.theme', 'light')")
    table = artifacts.write(session, "supervisor", "review", content=TABLES)
    tab.goto(f"{server['url']}/view/{session}/{table.record.id}")
    frames = tab.locator(".md-table")
    expect(frames.first.get_by_role("columnheader")).to_have_text(
        ["finding", "where", "what to do"]
    )
    expect(tab.locator(".artifact-head")).to_have_count(0)
    # The tables take the reading column's width (a size container in a column that shrank
    # to its content would collapse): the prose one wraps to fit, the matrix scrolls.
    column = tab.locator(".artifact-markdown").evaluate("(one) => one.clientWidth")
    assert column >= 700, column
    prose, many = tab.locator(".artifact-tab").evaluate(MEASURE_TABLES, ".artifact-tab")
    assert prose["client"] >= column - 2, (prose, column)
    assert prose["scroll"] <= prose["client"] and prose["sticking"] == 0, prose
    assert many["client"] >= column - 2 and many["scroll"] > many["client"], many
    assert prose["sideways"] == many["sideways"] == [], (prose, many)
    shot(tab, "table-light")


# The tab scrolls to the end of a record taller than the window (it is a region that
# scrolls itself, as the Shell's are): what scrolls under the pointer, and whether the
# window itself has a scrollbar.
NO_PAGE_SCROLL = """() => {
  const tab = document.querySelector(".artifact-tab");
  const page = document.scrollingElement;
  return {
    tab: tab.scrollHeight <= tab.clientHeight,
    page: page.scrollHeight <= page.clientHeight,
  };
}"""


@pytest.mark.parametrize("size", [(1280, 800), (390, 844)])
def test_the_tab_scrolls_a_long_record_to_its_end(page: Page, server, repo, tmp_path, shot, size):
    width, height = size
    session = designed_session(repo, tmp_path)
    page.set_viewport_size({"width": width, "height": height})
    log_in(page, server)
    long = "# Long\n\n" + "".join(f"Paragraph {i} of the long record.\n\n" for i in range(80))
    markdown = artifacts.write(session, "supervisor", "long", content=long)
    page.goto(f"{server['url']}/view/{session}/{markdown.record.id}")
    last = page.get_by_text("Paragraph 79 of the long record.")
    expect(page.get_by_role("heading", name="Long")).to_be_in_viewport()
    expect(last).not_to_be_in_viewport()
    page.mouse.move(width / 2, height / 2)
    for _ in range(30):
        page.mouse.wheel(0, 1000)
    expect(last).to_be_in_viewport()
    shot(page, f"markdown-end-{width}")

    lines = "".join(f"line_{i} = {i}\n" for i in range(200))
    text = artifacts.write(session, "supervisor", "ship/x/long.py", content=lines)
    page.goto(f"{server['url']}/view/{session}/{text.record.id}")
    code = page.get_by_role("table", name="ship/x/long.py")
    expect(code.get_by_text("line_0 = 0")).to_be_in_viewport()
    page.mouse.move(width / 2, height / 2)
    for _ in range(30):
        page.mouse.wheel(0, 1000)
    expect(code.get_by_text("line_199 = 199")).to_be_in_viewport()
    bar = page.locator(".code-bar")
    expect(bar).to_be_in_viewport()
    box = bar.bounding_box()
    assert box is not None and box["y"] == 0, box  # it sticks at the top
    shot(page, f"text-end-{width}")


def test_a_short_record_and_an_image_fill_the_tab_with_nothing_to_scroll(
    page: Page, server, repo, tmp_path, shot
):
    session = designed_session(repo, tmp_path)
    page.set_viewport_size({"width": 1280, "height": 800})
    log_in(page, server)
    design = artifacts.find(session, "ship/x/design")[1].id
    image = artifacts.find(session, "ship/x/shot.png")[1].id
    for record, name in [(design, "markdown"), (image, "image")]:
        page.goto(f"{server['url']}/view/{session}/{record}")
        expect(page.locator(".artifact-tab").first).to_be_visible()
        expect(page.get_by_text("Loading…")).to_have_count(0)
        assert page.evaluate(NO_PAGE_SCROLL) == {"tab": True, "page": True}, name
        box = page.locator(".artifact-tab").bounding_box()
        assert box is not None and box["height"] == 800, (name, box)
        shot(page, f"short-{name}")
