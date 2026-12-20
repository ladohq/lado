"""The main screen in a browser: the rail and its sections, a session's tabs, the link that
logs in on any page, the theme. Database → API → UI, behind the token."""

import time
import uuid
import warnings
from urllib.parse import urlsplit

import agent_helpers
import pytest
from playwright.sync_api import Page, Request, Response, expect

from lado import loop, runtime, state

pytestmark = pytest.mark.ui

SECTIONS = ["Home", "Needs you", "Sessions", "Projects", "Kits", "Settings"]


def running_session(repo) -> str:
    session = f"ui-{uuid.uuid4().hex[:6]}"
    runtime.start_session(str(repo), session, None, "fake")
    agent_helpers.wait_for(
        lambda: state.get_agent(session, "supervisor").status == state.IDLE, "idle", session
    )
    agent_helpers.wait_for(lambda: loop.running(session), "the session loop", session)
    return session


def log_in(page: Page, server) -> None:
    page.goto(f"{server['url']}/?token={server['token']}")
    assert page.url == f"{server['url']}/"


SLOW_LIVE_S = 2.0  # five times the slowest open of the stream measured under load (LAD-305)


def goto_live(page: Page, url: str) -> None:
    """Go to `url` and wait up to 15 s for the banner's status to read `live`: a session's
    page draws nothing before the change feed's stream opens. A timeout fails, and a `live`
    later than `SLOW_LIVE_S` warns, with each request of `/api/events` and what came of it."""
    start = time.monotonic()
    sent: list[tuple[Request, list[str]]] = []

    def since() -> str:
        return f"{time.monotonic() - start:.2f} s"

    def record(request: Request) -> list[str] | None:
        return next((notes for each, notes in sent if each is request), None)

    def on_request(request: Request) -> None:
        if urlsplit(request.url).path == "/api/events":
            sent.append((request, [f"sent at {since()}"]))

    def on_response(response: Response) -> None:
        notes = record(response.request)
        if notes is not None:
            notes.append(f"answered {response.status} at {since()}")

    def on_failed(request: Request) -> None:
        notes = record(request)
        if notes is not None:
            notes.append(f"failed at {since()}: {request.failure}")

    def told() -> str:
        if not sent:
            return "\n  (no request of /api/events)"
        lines = []
        for _request, notes in sent:
            if len(notes) == 1:
                notes = [*notes, "no answer"]
            lines.append("\n  /api/events " + ", ".join(notes))
        return "".join(lines)

    events = {"request": on_request, "response": on_response, "requestfailed": on_failed}
    for event, handler in events.items():
        page.on(event, handler)
    try:
        page.goto(url)
        status = page.get_by_role("banner").get_by_role("status")
        try:
            expect(status).to_have_text("live", timeout=15000)
        except AssertionError:
            word = status.inner_text() if status.count() else "(no status)"
            raise AssertionError(
                f"the stream did not open within 15 s at {url}; status: {word}{told()}"
            ) from None
        took = time.monotonic() - start
        if took > SLOW_LIVE_S:
            warnings.warn(
                f"the stream opened {took:.2f} s after going to {url}{told()}",
                UserWarning,
                stacklevel=2,
            )
    finally:
        for event, handler in events.items():
            page.remove_listener(event, handler)


def test_the_link_opens_the_page_it_names_and_the_session_shows_there(
    page: Page, server, repo, shot
):
    session = running_session(repo)

    page.goto(f"{server['url']}/sessions/{session}/flows?token={server['token']}")
    assert page.url == f"{server['url']}/sessions/{session}/flows"  # the token left the bar
    [cookie] = page.context.cookies()
    assert cookie["name"] == f"lado_token_{server['port']}"
    assert cookie["httpOnly"] and cookie["sameSite"] == "Strict"

    view = page.get_by_role("region", name=f"Session {session}")
    expect(view.get_by_text("No flow runs yet")).to_be_visible()
    bar = page.get_by_role("banner")  # the session's head
    expect(bar.get_by_role("img", name="running")).to_be_visible()
    expect(page.get_by_role("navigation", name="Sessions").get_by_role("link")).to_contain_text(
        [session]
    )
    shot(page)

    view.get_by_role("link", name="Agents").click()
    # The terminals are open, so the session's column is narrow: the tab is its list.
    expect(page).to_have_url(f"{server['url']}/sessions/{session}/agents")
    view.get_by_role("navigation", name="Agents").get_by_role("link", name="supervisor").click()
    expect(page).to_have_url(f"{server['url']}/sessions/{session}/agents/supervisor")
    page.reload()  # an address of the UI holds on a reload
    expect(view.get_by_role("region", name="Agent supervisor")).to_be_visible()

    runtime.stop_session(session)
    page.reload()
    expect(bar.get_by_role("img", name="stopped")).to_be_visible()
    shot(page, "stopped")


def test_every_rail_item_opens_its_section(page: Page, server, shot):
    log_in(page, server)
    rail = page.get_by_role("navigation", name="Sections")
    for name in SECTIONS:
        rail.get_by_role("link", name=name, exact=True).click()
        expect(page.get_by_role("banner").get_by_role("heading")).to_have_text(name)
        expect(rail.get_by_role("link", name=name, exact=True)).to_have_attribute(
            "aria-current", "page"
        )
        shot(page, name.lower().replace(" ", "-"))
    page.goto(f"{server['url']}/no/such/page")
    expect(page.get_by_role("banner").get_by_role("heading")).to_have_text("Not found")
    shot(page, "not-found")


def test_a_bundle_of_another_version_than_the_servers_shows_a_banner(page: Page, server, shot):
    # The built bundle knows the version it was built for: the server's own here.
    with page.expect_response(f"{server['url']}/api/health") as health:
        log_in(page, server)
    assert health.value.json()["version"] == server["version"]
    expect(page.get_by_role("banner").get_by_role("status")).to_have_text("live")
    expect(page.get_by_role("alert")).to_have_count(0)

    # A server left running across an upgrade answers another version.
    page.route(
        f"{server['url']}/api/health",
        lambda route: route.fulfill(json={"ok": True, "version": "0.0.1"}),
    )
    page.reload()
    banner = page.get_by_role("alert")
    # Mostly the tab is the old one: a reload is offered first.
    expect(banner).to_have_text(
        f"This page is LADO {server['version']}, the server runs 0.0.1: reload the page.Reload"
    )
    shot(page, "reload")
    banner.get_by_role("button", name="Reload").click()
    # Still another version after the reload: the server is the old one.
    expect(banner).to_have_text(
        f"This page is LADO {server['version']}, the server runs 0.0.1, also after a reload: "
        "run lado ui, which restarts the server on its version."
    )
    shot(page, "restart")


def test_the_rail_collapses_and_stays_so(page: Page, server, shot):
    page.set_viewport_size({"width": 1600, "height": 900})
    log_in(page, server)
    rail = page.get_by_role("navigation", name="Sections")
    page.get_by_role("button", name="Collapse menu").click()
    expect(rail.get_by_text("Projects")).to_be_hidden()
    expect(rail.get_by_role("link", name="Projects")).to_be_visible()
    shot(page)
    page.reload()
    expect(page.get_by_role("button", name="Expand menu")).to_have_attribute(
        "aria-expanded", "false"
    )


def test_a_narrow_window_starts_with_the_rail_collapsed(page: Page, server, shot):
    page.set_viewport_size({"width": 800, "height": 700})
    log_in(page, server)
    expect(page.get_by_role("button", name="Expand menu")).to_be_visible()
    shot(page)


GROUND = {"light": "rgb(246, 247, 249)", "dark": "rgb(17, 19, 23)"}


def ground(page: Page) -> str:
    return page.evaluate("getComputedStyle(document.body).backgroundColor")


def test_the_theme_is_chosen_in_settings_and_follows_the_system(page: Page, server, shot):
    page.emulate_media(color_scheme="light")
    log_in(page, server)
    assert ground(page) == GROUND["light"]
    page.emulate_media(color_scheme="dark")  # System: as the computer says
    assert ground(page) == GROUND["dark"]

    page.emulate_media(color_scheme="light")
    page.get_by_role("navigation", name="Sections").get_by_role("link", name="Settings").click()
    page.get_by_role("radio", name="Dark").check()
    assert ground(page) == GROUND["dark"]
    shot(page, "dark")
    page.goto(f"{server['url']}/sessions")
    assert ground(page) == GROUND["dark"]  # remembered
    shot(page, "dark-sessions")

    page.emulate_media(color_scheme="dark")
    page.goto(f"{server['url']}/settings")
    page.get_by_role("radio", name="Light").check()
    assert ground(page) == GROUND["light"]


def test_without_the_token_the_page_says_how_to_get_in(page: Page, server, shot):
    page.goto(f"{server['url']}/settings")
    expect(page.get_by_role("alert")).to_have_text("no valid token: open the link `lado ui` prints")
    assert page.request.get(f"{server['url']}/api/sessions").status == 401
    shot(page)
