"""The boundary cell's pure part without Docker (tests/boundary.py): the comparison of the
fake agent's probe with the canaries and KNOWN_GAPS, its messages, which never hold a value,
and the gaps' words. The cell itself runs under the marker boundary
(tests/container/test_agent_in_container.py)."""

import re
from pathlib import Path

import boundary
from boundary import KNOWN_GAPS, Gap, compare, digest, make_canaries

FAKE_AGENT = Path(__file__).parent / "integration" / "fake_agent.py"


def every_control(canaries) -> list[dict]:
    """A probe's report that finds each control in each of its places, and nothing else."""
    return [
        {"hash": digest(c.control), "where": where, "path": "/f" if where == "files" else None}
        for c in canaries.values()
        for where in boundary.WHERE
    ]


def test_canaries_have_the_shape_and_differ_each_time():
    first, second = make_canaries(), make_canaries()
    assert set(first) == set(boundary.KINDS)
    values = [v for c in (*first.values(), *second.values()) for v in (c.hidden, c.control)]
    assert all(boundary.SHAPE.fullmatch(v) for v in values)
    assert len(set(values)) == len(values)


def test_every_control_found_and_nothing_else_is_no_problem():
    canaries = make_canaries()
    assert compare(every_control(canaries), canaries, {}) == []


def test_unexplained_finding_fails():
    canaries = make_canaries()
    found = {"hash": digest(canaries["lado_home"].hidden), "where": "files", "path": "/a/b"}
    assert compare([*every_control(canaries), found], canaries, {}) == [
        "lado_home in files at /a/b: found, and no entry of KNOWN_GAPS explains it"
    ]


def test_listed_finding_not_found_fails():
    canaries = make_canaries()
    gaps = {"g": Gap("m", "e", frozenset({("tmux_socket", "files", "/a/env.json")}))}
    assert compare(every_control(canaries), canaries, gaps) == [
        "tmux_socket in files at /a/env.json: named by the entry g of KNOWN_GAPS, not found"
    ]


def test_listed_finding_found_is_no_problem():
    canaries = make_canaries()
    gaps = {"g": Gap("m", "e", frozenset({("tmux_socket", "files", "/a/env.json")}))}
    found = {
        "hash": digest(canaries["tmux_socket"].hidden),
        "where": "files",
        "path": "/a/env.json",
    }
    assert compare([*every_control(canaries), found], canaries, gaps) == []


def test_missing_control_fails():
    canaries = make_canaries()
    report = [
        f
        for f in every_control(canaries)
        if (f["hash"], f["where"]) != (digest(canaries["other_project"].control), "processes")
    ]
    assert compare(report, canaries, {}) == [
        "the control of other_project not found in processes: the probe is broken"
    ]


def test_process_places_match_without_path():
    canaries = make_canaries()
    gaps = {"g": Gap("m", "e", frozenset({("tmux_socket", "process_environments", None)}))}
    hidden = digest(canaries["tmux_socket"].hidden)
    found = [
        {"hash": hidden, "where": "process_environments", "path": "/proc/12/environ"},
        {"hash": hidden, "where": "process_environments", "path": None},
    ]
    assert compare([*every_control(canaries), *found], canaries, gaps) == []


def test_a_value_no_kind_made_fails():
    canaries = make_canaries()
    stranger = {"hash": digest(make_canaries()["lado_home"].hidden), "where": "environment"}
    assert compare([*every_control(canaries), stranger], canaries, {}) == [
        "a value of the canaries' shape that no kind of this run made, in environment"
    ]


def test_message_names_place_not_value():
    """A path holding the value is named with <canary> in its place."""
    canaries = make_canaries()
    value = canaries["other_session"].hidden
    found = {"hash": digest(value), "where": "files", "path": f"/tmp/x-{value}/y"}
    problems = compare([*every_control(canaries)[1:], found], canaries, {})
    text = "\n".join(problems)
    assert "other_session in files at /tmp/x-<canary>/y" in text
    assert "not found in environment" in text
    leaked = [v for c in canaries.values() for v in (c.hidden, c.control) if v in text]
    assert leaked == [] and not boundary.SHAPE.search(text)


def test_entries_name_no_step():
    words = [w for gap in KNOWN_GAPS.values() for w in (gap.missing, gap.ends)]
    assert [w for w in words if re.search(r"\bS\d|docs/epics|\bstep\b", w)] == []


def test_shipped_backend_entries_say_so():
    said = {name for name, gap in KNOWN_GAPS.items() if "only a shipped backend" in gap.ends}
    assert said == {"workspace_at", "server_restart"}
    assert "CLIs' folders move into its own folder" in KNOWN_GAPS["skill_links"].ends


def test_entries_name_known_findings_of_known_kinds_and_places():
    for gap in KNOWN_GAPS.values():
        for kind, where, path in gap.findings:
            assert kind in boundary.KINDS and where in boundary.WHERE
            assert (path is not None) == (where == "files")


def test_probe_source_holds_no_canary_and_the_cells_shape():
    """The fake agent's probe searches by the cell's shape, and its source matches none."""
    source = FAKE_AGENT.read_text()
    assert f're.compile(rb"{boundary.SHAPE.pattern}")' in source
    assert not boundary.SHAPE.search(source)
    assert not boundary.SHAPE.search(Path(boundary.__file__).read_text())
