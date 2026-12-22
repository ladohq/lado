"""The process's kept lists of models (lado.model_lists)."""

import os
import threading
import time

import pytest

from lado import model_lists
from lado.providers import base


class Counting:
    """A provider stand-in whose list command counts its runs and gives `answers` in turn
    (the last one again once they run out)."""

    command = "fakecli"

    def __init__(self, sources=(), answers=None, name="fake", wait=0.0):
        self.name = name
        self.sources = tuple(sources)
        self.answers = list(answers or [base.ModelList(models=("a", "b"), command="fake models")])
        self.wait = wait
        self.runs = 0

    def model_list_sources(self, env):
        return self.sources

    def model_list(self, env):
        self.runs += 1
        if self.wait:
            time.sleep(self.wait)
        return self.answers[min(self.runs, len(self.answers)) - 1]


@pytest.fixture
def program(tmp_path):
    folder = tmp_path / "bin"
    folder.mkdir()
    path = folder / "fakecli"
    path.write_text("#!/bin/sh\n")
    path.chmod(0o755)
    return path


@pytest.fixture
def env(program):
    return {"PATH": str(program.parent), "HOME": "/home/someone"}


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(model_lists, "clock", lambda: now[0])
    return now


@pytest.fixture(autouse=True)
def forgotten():
    model_lists.forget()
    yield
    model_lists.forget()


def test_a_second_read_runs_no_command(env, clock):
    cli = Counting()
    first, kept = model_lists.read(cli, env)
    assert (first.models, kept) == (("a", "b"), False)
    second, kept = model_lists.read(cli, env)
    assert (second, kept) == (first, True)
    assert cli.runs == 1


def test_a_touched_source_file_reads_again(tmp_path, env, clock):
    config = tmp_path / "config.json"
    config.write_text("{}")
    cli = Counting([config])
    model_lists.read(cli, env)
    config.write_text('{"provider": {}}')
    _, kept = model_lists.read(cli, env)
    assert (kept, cli.runs) == (False, 2)


def test_a_source_file_added_reads_again(tmp_path, env, clock):
    config = tmp_path / "auth.json"
    cli = Counting([config])
    model_lists.read(cli, env)
    config.write_text("{}")
    model_lists.read(cli, env)
    assert cli.runs == 2


def test_a_file_added_to_a_source_folder_reads_again(tmp_path, env, clock):
    folder = tmp_path / "config"
    folder.mkdir()
    cli = Counting([folder])
    model_lists.read(cli, env)
    (folder / "opencode.jsonc").write_text("{}")
    model_lists.read(cli, env)
    assert cli.runs == 2


def test_a_replaced_program_with_the_same_mtime_reads_again(program, env, clock):
    cli = Counting()
    model_lists.read(cli, env)
    old = os.stat(program)
    new = program.with_name("fakecli.new")
    new.write_text("#!/bin/sh\n")
    new.chmod(0o755)
    os.utime(new, ns=(old.st_atime_ns, old.st_mtime_ns))  # npm installs with fixed times
    os.replace(new, program)
    _, kept = model_lists.read(cli, env)
    assert (kept, cli.runs) == (False, 2)


def test_ten_minutes_read_again(env, clock):
    cli = Counting()
    model_lists.read(cli, env)
    clock[0] += model_lists.KEPT - 1
    model_lists.read(cli, env)
    assert cli.runs == 1
    clock[0] += 1
    model_lists.read(cli, env)
    assert cli.runs == 2
    assert model_lists.KEPT == 600


def test_another_environment_is_another_list(env, clock):
    cli = Counting()
    model_lists.read(cli, env)
    model_lists.read(cli, {**env, "OPENROUTER_API_KEY": "sk-other"})
    model_lists.read(cli, env)
    assert cli.runs == 2


def test_fresh_reads_now_and_keeps_the_new_list(env, clock):
    new = base.ModelList(models=("a", "b", "c"), command="fake models")
    cli = Counting(answers=[base.ModelList(models=("a",)), new])
    model_lists.read(cli, env)
    listed, kept = model_lists.read(cli, env, fresh=True)
    assert (listed, kept) == (new, False)
    assert model_lists.read(cli, env) == (new, True)
    assert cli.runs == 2


def test_the_digest_holds_no_value_of_the_environment(env, clock):
    model_lists.read(Counting(), {**env, "OPENROUTER_API_KEY": "sk-secret-value"})
    assert "sk-secret-value" not in repr(model_lists._kept)


def test_a_failed_read_is_not_kept(env, clock):
    failed = base.ModelList(command="fake models", why="`fake models` failed: offline")
    good = base.ModelList(models=("a",), command="fake models")
    cli = Counting(answers=[failed, good])
    assert model_lists.read(cli, env) == (failed, False)
    assert model_lists.read(cli, env) == (good, False)
    assert cli.runs == 2


def test_a_failure_after_an_expired_list_gives_the_failure(env, clock):
    good = base.ModelList(models=("a",), command="fake models")
    failed = base.ModelList(command="fake models", why="`fake models` timed out")
    cli = Counting(answers=[good, failed, good])
    model_lists.read(cli, env)
    clock[0] += model_lists.KEPT
    assert model_lists.read(cli, env) == (failed, False)
    assert model_lists.read(cli, env) == (good, False)  # the failure dropped the old list
    assert cli.runs == 3


def test_a_failed_fresh_read_drops_the_kept_list(env, clock):
    good = base.ModelList(models=("a",), command="fake models")
    failed = base.ModelList(command="fake models", why="`fake models` failed: offline")
    cli = Counting(answers=[good, failed, good])
    model_lists.read(cli, env)
    assert model_lists.read(cli, env, fresh=True) == (failed, False)
    assert model_lists.read(cli, env) == (good, False)  # read again, not the older list
    assert cli.runs == 3


def test_a_fixed_answer_is_kept(env, clock):
    fixed = base.ModelList(("sonnet",), why="no list beyond its aliases", fixed=True)
    cli = Counting(answers=[fixed])
    model_lists.read(cli, env)
    assert model_lists.read(cli, env) == (fixed, True)
    assert cli.runs == 1


def test_two_readers_of_one_key_run_its_command_once(env):
    cli = Counting(wait=0.3)
    got = []
    readers = [
        threading.Thread(target=lambda: got.append(model_lists.read(cli, env)[0])) for _ in "ab"
    ]
    for reader in readers:
        reader.start()
    for reader in readers:
        reader.join()
    assert cli.runs == 1
    assert got[0] == got[1] == cli.answers[0]


def test_a_slow_read_holds_no_other_key(env):
    slow, quick = Counting(name="slow", wait=1.0), Counting(name="quick")
    reader = threading.Thread(target=model_lists.read, args=(slow, env))
    reader.start()
    time.sleep(0.1)
    started = time.monotonic()
    model_lists.read(quick, env)
    assert time.monotonic() - started < 0.5
    reader.join()


def test_the_lists_of_one_call_read_each_cli_once_and_anew_once(env, clock):
    cli = Counting()
    model_lists.read(cli, env)
    lists = model_lists.Lists(lambda provider: env)
    lists(cli)
    lists(cli)
    assert cli.runs == 1
    lists.anew(cli)
    lists.anew(cli)  # read now already within this call
    assert cli.runs == 2


def test_the_lists_of_one_call_read_at_once(env):
    slow = [Counting(name=f"slow{i}", wait=0.5) for i in range(3)]
    lists = model_lists.Lists(lambda provider: env)
    started = time.monotonic()
    lists.read_all(slow)
    assert time.monotonic() - started < 1.2
    assert [cli.runs for cli in slow] == [1, 1, 1]
    for cli in slow:
        lists(cli)
    assert [cli.runs for cli in slow] == [1, 1, 1]
