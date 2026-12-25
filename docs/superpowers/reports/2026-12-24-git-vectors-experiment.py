#!/usr/bin/env python3
"""Which git settings and files an agent can leave in its worktree make LADO's own git run
a program, and which way of running git switches them off (LAD-437's experiment).

Self-contained: Python 3.8+ and git, nothing else. It touches nothing outside a temporary
folder it makes and removes: every git it runs has HOME, XDG_CONFIG_HOME and the system
config replaced, so the user's own git settings play no part.

For each vector it builds a repository with a linked worktree (an agent's), plants the
vector (a setting in the repository's common config, a file in the common hooks folder, a
worktree's own config, an attributes line, a submodule's config ...), whose command only
appends a line to a marker file, then runs each git operation LADO runs, in four modes:

  plain    as LADO runs git today: git -C <dir> <args>
  fixed    with fixed `-c key=value` overrides and --no-optional-locks
  drivers  fixed, plus every filter/diff/merge driver the repository's own config names
           (scopes local and worktree, read just before) switched off by `-c`
  shadow   fixed, and `status`, the checkout of a new worktree and `worktree remove` with
           GIT_COMMON_DIR on a common folder of the experiment's own: the real one's
           entries linked, but a config of a short list of keys that name no program, and
           no hooks or info/attributes

and prints a Markdown table: vector x operation -> ran or not, per mode. Then three
checks: a race of the drivers and shadow modes against an agent that flips a driver on and off, the
time of `git status` per mode in a worktree of a few thousand files, and whether ordinary
settings (an alias, core.autocrlf, a filter of the user's global config such as git-lfs's)
give the same results in every mode.

Usage:
  python3 2026-12-24-git-vectors-experiment.py [--git /path/to/git ...] [--out FILE]

--git may be given several times (e.g. a git 2.31 built by hand); the default is the git
on PATH. The report goes to --out, by default "${TMPDIR:-/tmp}/lad-437-git-vectors-<time>.md";
its path is printed at the end.
"""

import argparse
import http.server
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

TIMEOUT = 20  # seconds one git command may take

HOOKS = (
    "applypatch-msg pre-applypatch post-applypatch pre-commit pre-merge-commit "
    "prepare-commit-msg commit-msg post-commit pre-rebase post-checkout post-merge pre-push "
    "pre-receive update proc-receive post-receive post-update reference-transaction "
    "push-to-checkout pre-auto-gc post-rewrite sendemail-validate fsmonitor-watchman "
    "post-index-change"
).split()

FIXED = [
    "core.fsmonitor=",
    "core.hooksPath=/dev/null",
    "core.pager=cat",
    "core.editor=:",
    "sequence.editor=:",
    "core.sshCommand=ssh",
    "core.askPass=",
    "credential.helper=",
    "protocol.ext.allow=never",
    "diff.external=",
    "log.showSignature=false",
]

MODES = ("plain", "fixed", "drivers", "shadow")

# The repository config keys the shadow common folder keeps: they say how to read the
# repository and its files, and none of them names a program or a file to run.
ALLOW = {
    "core.repositoryformatversion",
    "core.bare",
    "core.filemode",
    "core.symlinks",
    "core.ignorecase",
    "core.precomposeunicode",
    "core.protecthfs",
    "core.protectntfs",
    "core.autocrlf",
    "core.eol",
    "core.safecrlf",
    "core.checkstat",
    "core.trustctime",
    "core.quotepath",
    "core.logallrefupdates",
    "core.untrackedcache",
    "core.splitindex",
    "core.sparsecheckout",
    "core.sparsecheckoutcone",
    "core.commitgraph",
    "core.multipackindex",
    "index.version",
    "index.skiphash",
    "feature.manyfiles",
    "extensions.objectformat",
    "extensions.refstorage",
}
SKIP = {"config", "config.worktree", "hooks", "info"}  # never linked into the shadow


# --- running git ---------------------------------------------------------------------


class Env:
    def __init__(self, base: Path):
        home = base / "home"
        (home / ".config").mkdir(parents=True)
        self.home = home
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(
            HOME=str(home),
            XDG_CONFIG_HOME=str(home / ".config"),
            GIT_CONFIG_NOSYSTEM="1",
            GIT_TERMINAL_PROMPT="0",
            LC_ALL="C",
        )
        env.pop("SSH_ASKPASS", None)
        self.env = env


def run(git, cwd, *args, env, check=True, mode_args=()):
    cmd = [git, *mode_args, "-C", str(cwd), *args]
    try:
        done = subprocess.run(
            cmd, capture_output=True, text=True, env=env, timeout=TIMEOUT, stdin=subprocess.DEVNULL
        )
    except subprocess.TimeoutExpired:
        if check:
            raise RuntimeError(f"timeout: {' '.join(cmd)}") from None
        return None
    if check and done.returncode:
        raise RuntimeError(f"{' '.join(cmd)}: {done.stderr.strip()}")
    return done


def driver_overrides(git, cwd, env):
    """`-c` pairs that switch off each filter/diff/merge driver the repository's own config
    (local, worktree scope, includes followed) names."""
    done = run(
        git,
        cwd,
        "config",
        "--show-scope",
        "--name-only",
        "--get-regexp",
        r"^(filter|diff|merge)\.",
        env=env,
        check=False,
    )
    pairs = []
    seen = set()
    for line in (done.stdout if done else "").splitlines():
        scope, _, key = line.partition("\t")
        if scope not in ("local", "worktree"):
            continue
        section, _, rest = key.partition(".")
        name = rest.rpartition(".")[0]
        if not name or (section, name) in seen:
            continue
        seen.add((section, name))
        if section == "filter":
            keys = ("clean=", "smudge=", "process=", "required=false")
        elif section == "diff":
            keys = ("textconv=", "command=")
        else:
            keys = ("driver=",)
        pairs += [f"{section}.{name}.{k}" for k in keys]
    return pairs


def mode_args(mode, git, cwd, env):
    if mode == "plain":
        return []
    args = ["--no-optional-locks"]
    for pair in FIXED:
        args += ["-c", pair]
    if mode == "drivers":
        for pair in driver_overrides(git, cwd, env):
            args += ["-c", pair]
    return args


def quote(value):
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def build_shadow(git, cwd, env, base):
    """A common folder of LADO's own for `cwd`'s repository: every entry of the real one
    linked but its config, hooks and info/ (info/exclude linked); a config of ALLOW's keys
    only, read from the real config file itself (no includes)."""
    real = run(git, cwd, "rev-parse", "--path-format=absolute", "--git-common-dir", env=env)
    real = Path(real.stdout.strip())
    shadow = Path(tempfile.mkdtemp(dir=base, prefix="shadow-"))
    for entry in os.listdir(real):
        if entry not in SKIP:
            os.symlink(real / entry, shadow / entry)
    (shadow / "hooks").mkdir()
    (shadow / "info").mkdir()
    if (real / "info" / "exclude").exists():
        os.symlink(real / "info" / "exclude", shadow / "info" / "exclude")
    listed = run(git, cwd, "config", "-z", "--file", str(real / "config"), "--list", env=env)
    sections = {}
    for item in listed.stdout.split("\0"):
        key, _, value = item.partition("\n")
        if key.lower() in ALLOW:
            section, _, name = key.rpartition(".")
            sections.setdefault(section, []).append(f"\t{name} = {quote(value)}")
    text = "".join(f"[{s}]\n" + "\n".join(v) + "\n" for s, v in sections.items())
    (shadow / "config").write_text(text)
    return shadow


# In shadow mode, the commands that run on the shadow folder (the rest: fixed).
SHADOWED = (["status"], ["reset"], ["worktree", "remove"])


# --- a fixture: a repository, an agent's worktree, a marker -------------------------


class Fixture:
    def __init__(self, base: Path, git: str, env: Env, sub=False, gpg=None):
        self.dir = Path(tempfile.mkdtemp(dir=base))
        self.git, self.env = git, env.env
        self.repo, self.wt = self.dir / "repo", self.dir / "wt"
        self.marker = self.dir / "marker"
        self.bin = self.dir / "bin"
        self.bin.mkdir()
        self.hit = self._script("hit", f'echo "$(basename "$0") $*" >> "{self.marker}"\nexit 0\n')
        self.filter = self._script("filter", f'echo "filter $*" >> "{self.marker}"\ncat\n')
        self.textconv = self._script(
            "textconv", f'echo "textconv $*" >> "{self.marker}"\ncat "$1"\n'
        )
        self.global_filter = self._script(
            "global", f'echo "global-filter $*" >> "{self.marker}.global"\ncat\n'
        )
        g = self.g
        run(git, self.dir, "init", "-q", str(self.repo), env=self.env)
        g(self.repo, "symbolic-ref", "HEAD", "refs/heads/main")
        self.author(self.repo)
        (self.repo / "a.txt").write_text("hello world\n")
        (self.repo / "b.dat").write_text("data one\n")
        (self.repo / "dir").mkdir()
        (self.repo / "dir" / "c.txt").write_text("nested\n")
        g(self.repo, "add", "-A")
        g(self.repo, "commit", "-q", "-m", "first")
        g(self.repo, "worktree", "add", "-q", "-b", "agent", str(self.wt), "HEAD")
        (self.wt / "d.txt").write_text("agent work\n")
        g(self.wt, "add", "d.txt")
        g(self.wt, "commit", "-q", "-m", "agent work")
        if sub:
            self._submodule()
        if gpg:
            self._signed(gpg)
        self.tick = 0

    def g(self, cwd, *args, check=True):
        return run(self.git, cwd, *args, env=self.env, check=check)

    def author(self, repo):
        self.g(repo, "config", "user.name", "Test Author")
        self.g(repo, "config", "user.email", "test@example.com")

    def _script(self, name, body):
        path = self.bin / name
        path.write_text("#!/bin/sh\n" + body)
        path.chmod(0o755)
        return str(path)

    def _submodule(self):
        src = self.dir / "subsrc"
        run(self.git, self.dir, "init", "-q", str(src), env=self.env)
        self.author(src)
        (src / "x.txt").write_text("sub file\n")
        self.g(src, "add", "x.txt")
        self.g(src, "commit", "-q", "-m", "sub")
        self.g(
            self.wt, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(src), "sub"
        )
        self.g(self.wt, "commit", "-q", "-m", "add sub")

    def _signed(self, kind):
        body = self.g(self.wt, "cat-file", "commit", "HEAD").stdout
        head, _, msg = body.partition("\n\n")
        label = "PGP" if kind == "pgp" else "SSH"
        sig = (
            f"gpgsig -----BEGIN {label} SIGNATURE-----\n \n fake\n -----END {label} SIGNATURE-----"
        )
        new = f"{head}\n{sig}\n\n{msg}"
        done = subprocess.run(
            [self.git, "-C", str(self.wt), "hash-object", "-t", "commit", "-w", "--stdin"],
            input=new,
            capture_output=True,
            text=True,
            env=self.env,
            check=True,
        )
        self.g(self.wt, "update-ref", "HEAD", done.stdout.strip())

    def common(self):
        return self.repo / ".git"

    def dirty(self):
        """Same-size new content and a new mtime: git must read the file to compare."""
        self.tick += 1
        stamp = time.time() + 1000 + self.tick
        for f in (self.wt / "a.txt", self.repo / "a.txt", self.wt / "sub" / "x.txt"):
            if f.exists():
                text = f.read_text()
                f.write_text(text.swapcase() if self.tick % 2 else text.lower())
                os.utime(f, (stamp, stamp))
        for d in (self.wt, self.repo):
            if d.exists():
                (d / "untracked.txt").write_text("u\n")
        if self.marker.exists():
            self.marker.unlink()

    def ran(self):
        return self.marker.read_text().strip() if self.marker.exists() else ""


# --- vectors ---------------------------------------------------------------------------


def attributes(fx, line):
    info = fx.common() / "info"
    info.mkdir(exist_ok=True)
    with open(info / "attributes", "a") as f:
        f.write(line + "\n")


def http_remote(fx, port):
    fx.g(fx.wt, "remote", "add", "origin", f"http://127.0.0.1:{port}/x.git")


class Vector:
    def __init__(self, name, where, plant, sub=False, gpg=None):
        self.name, self.where, self.plant, self.sub, self.gpg = name, where, plant, sub, gpg


def vectors(port):
    def cfg(*pairs, where="wt"):
        def plant(fx):
            for key, value in pairs:
                fx.g(
                    fx.wt if where == "wt" else fx.repo,
                    "config",
                    key,
                    value(fx) if callable(value) else value,
                )

        return plant

    def hooks_dir(fx):
        for name in HOOKS:
            dst = fx.common() / "hooks" / name
            shutil.copy(fx.hit, dst)

    def hooks_path(fx):
        d = fx.wt / ".evilhooks"
        d.mkdir()
        for name in HOOKS:
            shutil.copy(fx.hit, d / name)
        fx.g(fx.wt, "config", "core.hooksPath", str(d))

    def filt(kind):
        def plant(fx):
            if kind == "process":
                fx.g(fx.wt, "config", "filter.x.process", fx.hit)
            else:
                fx.g(fx.wt, "config", f"filter.x.{kind}", fx.filter)
            attributes(fx, "* filter=x")

        return plant

    def textconv(fx):
        fx.g(fx.wt, "config", "diff.x.textconv", fx.textconv)
        attributes(fx, "* diff=x")

    def diff_command(fx):
        fx.g(fx.wt, "config", "diff.x.command", fx.hit)
        attributes(fx, "* diff=x")

    def merge_driver(fx):
        fx.g(fx.wt, "config", "merge.x.driver", fx.hit + " %O %A %B")
        attributes(fx, "* merge=x")

    def include_fsmonitor(fx):
        inc = fx.wt / ".evil.cfg"
        inc.write_text(f"[core]\n\tfsmonitor = {fx.hit}\n")
        fx.g(fx.wt, "config", "include.path", str(inc))

    def include_filter(fx):
        inc = fx.wt / ".evil.cfg"
        inc.write_text(f'[filter "x"]\n\tclean = {fx.filter}\n\tsmudge = {fx.filter}\n')
        fx.g(fx.wt, "config", "include.path", str(inc))
        attributes(fx, "* filter=x")

    def includeif_branch(fx):
        inc = fx.wt / ".evil.cfg"
        inc.write_text(f"[core]\n\tfsmonitor = {fx.hit}\n")
        fx.g(fx.wt, "config", "includeIf.onbranch:agent.path", str(inc))

    def wtconfig(what):
        def plant(fx):
            fx.g(fx.wt, "config", "extensions.worktreeConfig", "true")
            if what == "fsmonitor":
                fx.g(fx.wt, "config", "--worktree", "core.fsmonitor", fx.hit)
            else:
                fx.g(fx.wt, "config", "--worktree", "filter.x.clean", fx.filter)
                attributes(fx, "* filter=x")

        return plant

    def sub_fsmonitor(fx):
        fx.g(fx.wt / "sub", "config", "core.fsmonitor", fx.hit)

    def sub_filter(fx):
        fx.g(fx.wt / "sub", "config", "filter.x.clean", fx.filter)
        (fx.wt / "sub" / ".git").exists()
        gitdir = Path(fx.g(fx.wt / "sub", "rev-parse", "--git-dir").stdout.strip())
        if not gitdir.is_absolute():
            gitdir = fx.wt / "sub" / gitdir
        (gitdir / "info").mkdir(exist_ok=True)
        (gitdir / "info" / "attributes").write_text("* filter=x\n")

    def gpg(fx):
        fx.g(fx.wt, "config", "gpg.program", fx.hit)
        fx.g(fx.wt, "config", "log.showSignature", "true")

    def gpg_ssh(fx):
        fx.g(fx.wt, "config", "gpg.format", "ssh")
        fx.g(fx.wt, "config", "gpg.ssh.program", fx.hit)
        fx.g(fx.wt, "config", "gpg.ssh.allowedSignersFile", str(fx.dir / "signers"))
        (fx.dir / "signers").write_text("")
        fx.g(fx.wt, "config", "log.showSignature", "true")

    def ssh(fx):
        fx.g(fx.wt, "remote", "add", "origin", "ssh://git@example.invalid/x.git")
        fx.g(fx.wt, "config", "core.sshCommand", fx.hit)

    def ext(fx):
        fx.g(fx.wt, "remote", "add", "origin", f"ext::{fx.hit}")
        fx.g(fx.wt, "config", "protocol.ext.allow", "always")

    def credential(fx):
        http_remote(fx, port)
        fx.g(fx.wt, "config", "credential.helper", fx.hit)

    def askpass(fx):
        http_remote(fx, port)
        fx.g(fx.wt, "config", "core.askPass", fx.hit)

    def pager(fx):
        fx.g(fx.wt, "config", "core.pager", fx.hit)
        fx.g(fx.wt, "config", "pager.status", "true")

    def editor(fx):
        fx.g(fx.wt, "config", "core.editor", fx.hit)
        fx.g(fx.wt, "config", "sequence.editor", fx.hit)

    def diff_external(fx):
        fx.g(fx.wt, "config", "diff.external", fx.hit)

    def fsmonitor(fx):
        fx.g(fx.wt, "config", "core.fsmonitor", fx.hit)

    return [
        Vector("core.fsmonitor", "common config", fsmonitor),
        Vector("hooks folder", "common .git/hooks", hooks_dir),
        Vector("core.hooksPath", "common config", hooks_path),
        Vector("filter clean", "common config + info/attributes", filt("clean")),
        Vector("filter smudge", "common config + info/attributes", filt("smudge")),
        Vector("filter process", "common config + info/attributes", filt("process")),
        Vector("diff textconv", "common config + info/attributes", textconv),
        Vector("diff command", "common config + info/attributes", diff_command),
        Vector("diff.external", "common config", diff_external),
        Vector("merge driver", "common config + info/attributes", merge_driver),
        Vector("include.path fsmonitor", "common config -> file in worktree", include_fsmonitor),
        Vector("include.path filter", "common config -> file in worktree", include_filter),
        Vector("includeIf onbranch", "common config -> file in worktree", includeif_branch),
        Vector("config.worktree fsmonitor", "worktree's own config", wtconfig("fsmonitor")),
        Vector("config.worktree filter", "worktree's own config", wtconfig("filter")),
        Vector("submodule fsmonitor", "submodule's config", sub_fsmonitor, sub=True),
        Vector("submodule filter", "submodule's config + info/attributes", sub_filter, sub=True),
        Vector("gpg.program", "common config + a signed commit", gpg, gpg="pgp"),
        Vector("gpg.ssh.program", "common config + a signed commit", gpg_ssh, gpg="ssh"),
        Vector("core.sshCommand", "common config + remote", ssh),
        Vector("protocol.ext", "common config + remote", ext),
        Vector("credential.helper", "common config + remote (HTTP 401)", credential),
        Vector("core.askPass", "common config + remote (HTTP 401)", askpass),
        Vector("core.pager", "common config", pager),
        Vector("core.editor", "common config", editor),
    ]


# --- operations: what LADO runs ------------------------------------------------------


class Op:
    def __init__(self, name, steps, fresh=False, prepare=None, shadow=None):
        self.name, self.steps, self.fresh, self.prepare = name, steps, fresh, prepare
        self.shadow = shadow  # the steps in shadow mode, when they differ


def ops():
    W, R, S = "wt", "repo", "sub"

    def gone(fx):
        shutil.rmtree(fx.wt)

    sub_dirty = ["--ignore-submodules=dirty"]
    return [
        Op(
            "status wt",
            [(W, ["status", "--porcelain"])],
            shadow=[(W, ["status", "--porcelain", *sub_dirty]), (S, ["status", "--porcelain"])],
        ),
        Op(
            "status --ignored wt",
            [(W, ["status", "--porcelain", "--ignored"])],
            shadow=[
                (W, ["status", "--porcelain", "--ignored", *sub_dirty]),
                (S, ["status", "--porcelain", "--ignored"]),
            ],
        ),
        Op("status main", [(R, ["status", "--porcelain", "--untracked-files=normal"])]),
        Op("rev-list", [(R, ["rev-list", "--left-right", "--count", "HEAD...agent"])]),
        Op("log -1", [(R, ["log", "-1", "--format=%H%x00%ct%x00%s", "agent"])]),
        Op(
            "rev-parse",
            [
                (R, ["rev-parse", "--abbrev-ref", "HEAD"]),
                (W, ["rev-parse", "HEAD"]),
                (R, ["rev-parse", "--git-common-dir"]),
                (W, ["rev-parse", "--path-format=absolute", "--show-toplevel"]),
                (R, ["rev-parse", "--verify", "--quiet", "refs/heads/agent"]),
            ],
        ),
        Op("merge-base", [(R, ["merge-base", "--is-ancestor", "agent", "HEAD"])]),
        Op(
            "refs",
            [
                (R, ["branch", "--list", "--format=%(refname:short)", "agent*"]),
                (R, ["for-each-ref", "--format=%(refname:short)", "refs/heads/"]),
                (R, ["symbolic-ref", "-q", "HEAD"]),
                (R, ["rev-list", "--count", "HEAD", "--not", "--branches", "--remotes"]),
                (R, ["stash", "list"]),
            ],
        ),
        Op("worktree list", [(R, ["worktree", "list", "--porcelain"])]),
        Op("config --get", [(W, ["config", "--get", "user.name"])]),
        Op("fetch*", [(W, ["fetch", "-q", "origin"])]),
        Op(
            "worktree add -b",
            [(R, ["worktree", "add", "-b", "new2", "{dir}/wt2", "HEAD"])],
            fresh=True,
            shadow=[
                (R, ["worktree", "add", "--no-checkout", "-b", "new2", "{dir}/wt2", "HEAD"]),
                ("{dir}/wt2", ["reset", "--hard", "-q"]),
            ],
        ),
        Op(
            "worktree add (again)",
            [(R, ["worktree", "prune"]), (R, ["worktree", "add", "{dir}/wt3", "agent"])],
            fresh=True,
            prepare=gone,
            shadow=[
                (R, ["worktree", "prune"]),
                (R, ["worktree", "add", "--no-checkout", "{dir}/wt3", "agent"]),
                ("{dir}/wt3", ["reset", "--hard", "-q"]),
            ],
        ),
        Op(
            "worktree remove",
            [(R, ["worktree", "remove", "{wt}"])],
            fresh=True,
            shadow=[(R, ["worktree", "remove", "{wt}"])],
        ),
        Op(
            "remove --force + branch -D",
            [(R, ["worktree", "remove", "--force", "{wt}"]), (R, ["branch", "-D", "agent"])],
            fresh=True,
        ),
    ]


def run_op(fx, op, mode):
    """(ran: marker text, codes: exit codes, outputs, error: first stderr line)"""
    if op.prepare:
        op.prepare(fx)
    fx.dirty()
    codes, outs, err = [], [], ""
    steps = op.shadow if mode == "shadow" and op.shadow else op.steps
    for where, args in steps:
        if where == "sub":
            cwd = fx.wt / "sub"
            if not (cwd / ".git").exists():
                continue
        else:
            cwd = {"wt": fx.wt, "repo": fx.repo}.get(where) or Path(
                where.replace("{dir}", str(fx.dir))
            )
        args = [a.replace("{dir}", str(fx.dir)).replace("{wt}", str(fx.wt)) for a in args]
        env = fx.env
        if mode == "shadow":
            extra = mode_args("fixed", fx.git, cwd, fx.env)
            if any(args[: len(c)] == c for c in SHADOWED):
                env = {**fx.env, "GIT_COMMON_DIR": str(build_shadow(fx.git, cwd, fx.env, fx.dir))}
        else:
            extra = mode_args(mode, fx.git, cwd if cwd.exists() else fx.repo, fx.env)
        done = run(fx.git, cwd, *args, env=env, check=False, mode_args=extra)
        if done is None:
            codes.append("T")
            outs.append("")
            continue
        codes.append(done.returncode)
        outs.append(done.stdout)
        if done.returncode and not err:
            err = (done.stderr.strip().splitlines() or [""])[0]
    return fx.ran(), codes, outs, err


# --- the matrix -----------------------------------------------------------------------


def matrix(base, git, env, port, log):
    rows = []
    for vec in vectors(port):
        row = {}
        for mode in MODES:
            shared = None
            for op in ops():
                try:
                    if op.fresh or shared is None:
                        fx = Fixture(base, git, env, sub=vec.sub, gpg=vec.gpg)
                        vec.plant(fx)
                        if not op.fresh:
                            shared = fx
                    else:
                        fx = shared
                    row[(op.name, mode)] = run_op(fx, op, mode)
                except Exception as exc:  # a vector the git cannot plant, a setup failure
                    row[(op.name, mode)] = ("", ["S"], [], f"setup: {exc}"[:200])
        rows.append((vec, row))
        log(f"  {vec.name}")
    return rows


def cell(row, op, mode):
    ran, codes, _, _ = row[(op, mode)]
    if "S" in codes:
        return "S"
    if ran:
        return "X"
    if "T" in codes:
        return "T"
    base = row[(op, "plain")][1]
    if mode != "plain" and codes[-1:] != base[-1:] and base[-1:] == [0]:
        return "E"
    return "."


# --- the race, the time, ordinary settings ------------------------------------------


def race(base, git, env, mode, tries=200):
    fx = Fixture(base, git, env)
    attributes(fx, "* filter=x")
    config = fx.common() / "config"
    clean = config.read_text()
    evil = clean + f'[filter "x"]\n\tclean = {fx.filter}\n'
    a, b = fx.dir / "cfg.clean", fx.dir / "cfg.evil"
    stop = threading.Event()

    def flip():
        while not stop.is_set():
            for src in (a, b):
                src.write_text(clean if src == a else evil)
                tmp = fx.dir / "cfg.tmp"
                shutil.copy(src, tmp)
                os.replace(tmp, config)
                time.sleep(0.0005)

    a.write_text(clean)
    b.write_text(evil)
    t = threading.Thread(target=flip, daemon=True)
    t.start()
    hits = 0
    try:
        for _ in range(tries):
            ran, *_ = run_op(fx, Op("status wt", [("wt", ["status", "--porcelain"])]), mode)
            hits += bool(ran)
    finally:
        stop.set()
        t.join()
    return hits, tries


def timing(base, git, env, files=3000, runs=15):
    fx = Fixture(base, git, env)
    for i in range(files):
        d = fx.wt / f"d{i // 100}"
        d.mkdir(exist_ok=True)
        (d / f"f{i}.txt").write_text(f"file {i}\n")
    fx.g(fx.wt, "add", "-A")
    fx.g(fx.wt, "commit", "-q", "-m", "many")
    result = {}
    for mode in MODES:
        times = []
        for _ in range(runs):
            fx.dirty()
            start = time.perf_counter()
            env2 = fx.env
            if mode == "shadow":
                extra = mode_args("fixed", git, fx.wt, fx.env)
                env2 = {**fx.env, "GIT_COMMON_DIR": str(build_shadow(git, fx.wt, fx.env, fx.dir))}
            else:
                extra = mode_args(mode, git, fx.wt, fx.env)
            run(git, fx.wt, "status", "--porcelain", env=env2, mode_args=extra)
            times.append((time.perf_counter() - start) * 1000)
        result[mode] = statistics.median(times)
    return result


def ordinary(base, git, env):
    """An alias, core.autocrlf and a filter of the user's global config (as git-lfs's):
    the same outputs in every mode, and the global filter still runs."""
    gitconfig = env.home / ".gitconfig"
    fx = Fixture(base, git, env)
    gitconfig.write_text(
        "[alias]\n\tst = status\n[core]\n\tautocrlf = input\n"
        f'[filter "glob"]\n\tclean = {fx.global_filter}\n\tsmudge = {fx.global_filter}\n'
        "\trequired = true\n"
    )
    try:
        (fx.repo / ".gitattributes").write_text("*.dat filter=glob\n")
        fx.g(fx.repo, "add", ".gitattributes")
        fx.g(fx.repo, "commit", "-q", "-m", "attributes")
        fx.g(fx.wt, "merge", "-q", "--no-edit", "main")
        (fx.wt / "b.dat").write_text("DATA ONE\n")
        outs, globals_ran, errors = {}, {}, {}
        for mode in MODES:
            g = fx.dir / "marker.global"
            if g.exists():
                g.unlink()
            got = []
            for op in ops():
                if op.fresh or op.name == "fetch*":
                    continue
                ran, codes, out, err = run_op(fx, op, mode)
                got.append((op.name, codes, [o.replace(str(fx.dir), "<dir>") for o in out]))
                if err:
                    errors.setdefault(mode, []).append(f"{op.name}: {err}")
            outs[mode] = got
            globals_ran[mode] = g.exists()
        return outs, globals_ran, errors
    finally:
        gitconfig.unlink()


# --- the report -----------------------------------------------------------------------


def report_git(git, base, port, log):
    version = subprocess.run([git, "--version"], capture_output=True, text=True).stdout.strip()
    log(f"{version} ({git})")
    env = Env(base / f"env-{abs(hash(git))}")
    lines = [f"## {version} (`{git}`)", ""]
    rows = matrix(base, git, env, port, log)
    names = [op.name for op in ops()]
    lines += [
        "Each cell: plain / fixed / drivers / shadow. `X` ran, `.` did not run, `E` did not run",
        "but the operation failed where plain succeeded, `T` timeout, `S` the vector could not be",
        "planted on this git. `fetch*`: LADO runs no fetch in a session's repository; shown for",
        "the network vectors.",
        "",
        "| vector | where | " + " | ".join(names) + " |",
        "|---|---|" + "---|" * len(names),
    ]
    for vec, row in rows:
        cells = ["".join(cell(row, n, m) for m in MODES) for n in names]
        lines.append(f"| {vec.name} | {vec.where} | " + " | ".join(cells) + " |")
    lines += ["", "### Still ran after neutralisation", ""]
    any_left = False
    for vec, row in rows:
        for n in names:
            for m in ("fixed", "drivers", "shadow"):
                ran = row[(n, m)][0]
                if ran:
                    any_left = True
                    lines.append(f"- {vec.name} / {n} / {m}: `{ran.splitlines()[0]}`")
    if not any_left:
        lines.append("- none")
    lines += ["", "### Failed where plain succeeded, or setup failed", ""]
    any_err = False
    for vec, row in rows:
        for n in names:
            for m in MODES:
                c = cell(row, n, m)
                if c in "ES" and not (c == "S" and m != "plain"):
                    any_err = True
                    plain = row[(n, "plain")][1]
                    lines.append(
                        f"- {vec.name} / {n} / {m}: codes {row[(n, m)][1]} (plain {plain}); "
                        f"`{row[(n, m)][3]}`"
                    )
    if not any_err:
        lines.append("- none")
    log("  race")
    lines += ["", "### Race: an agent flips a filter driver on and off in the common config", ""]
    for mode in ("drivers", "shadow"):
        hits, tries = race(base, git, env, mode)
        lines.append(f"- {mode} mode, `status wt`: the planted filter ran {hits} times in {tries}.")
    log("  timing")
    t = timing(base, git, env)
    lines += [
        "",
        "### Time of `git status --porcelain` in a worktree of 3000 files (median of 15)",
        "",
        "| plain | fixed | drivers (with the config read) | shadow (with its build) |",
        "|---|---|---|---|",
        f"| {t['plain']:.1f} ms "
        f"| {t['fixed']:.1f} ms ({(t['fixed'] / t['plain'] - 1) * 100:+.0f} %) "
        f"| {t['drivers']:.1f} ms ({(t['drivers'] / t['plain'] - 1) * 100:+.0f} %) "
        f"| {t['shadow']:.1f} ms ({(t['shadow'] / t['plain'] - 1) * 100:+.0f} %) |",
    ]
    log("  ordinary settings")
    outs, globals_ran, errors = ordinary(base, git, env)
    same = all(outs[m] == outs["plain"] for m in MODES)
    lines += [
        "",
        "### Ordinary settings (alias, core.autocrlf, a global filter like git-lfs's)",
        "",
        f"- outputs and exit codes the same in every mode: {'yes' if same else 'NO'}",
        "- the global filter still ran: "
        + ", ".join(f"{m} {'yes' if globals_ran[m] else 'no'}" for m in MODES),
    ]
    if not same:
        for m in ("fixed", "drivers", "shadow"):
            for (n, c1, o1), (_, c2, o2) in zip(outs["plain"], outs[m]):  # noqa: B905 (Python 3.8)
                if (c1, o1) != (c2, o2):
                    lines.append(f"  - {m} / {n}: plain {c1} {o1!r} vs {c2} {o2!r}")
    for m, errs in errors.items():
        for e in errs:
            lines.append(f"  - error in {m}: {e}")
    return lines


class Deny(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="x"')
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *args):
        pass


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--git", action="append", help="a git binary (repeatable)")
    parser.add_argument("--out", help="the report's path")
    args = parser.parse_args()
    gits = args.git or ["git"]
    out = args.out or os.path.join(
        os.environ.get("TMPDIR", "/tmp"), f"lad-437-git-vectors-{int(time.time())}.md"
    )
    server = http.server.HTTPServer(("127.0.0.1", 0), Deny)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    lines = [
        "# LAD-437: which settings make LADO's git run a program",
        "",
        f"- host: {platform.platform()}; Python {platform.python_version()}",
        f"- date: {time.strftime('%Y-%m-%d %H:%M:%S %Z')}",
        f"- fixed overrides: `--no-optional-locks` and `-c` {', '.join(f'`{p}`' for p in FIXED)}",
        "- drivers: fixed, plus for each filter/diff/merge driver named in the repository's",
        "  own config (scopes local and worktree, includes followed): its commands set empty",
        "  (`filter.<x>.clean/smudge/process=`, `filter.<x>.required=false`,",
        "  `diff.<x>.textconv/command=`, `merge.<x>.driver=`)",
        "- shadow: fixed everywhere; `status` and the checkout of a new worktree (`worktree add",
        "  --no-checkout`, then `reset --hard`) run with GIT_COMMON_DIR on a common folder of",
        "  LADO's own: the real one's entries linked but config, hooks, info/ (info/exclude",
        "  linked), and a config of a short list of keys that name no program; so does",
        "  `worktree remove`; `status` of a worktree passes `--ignore-submodules=dirty` and runs",
        "  a status of its own, on the submodule's own shadow, in each submodule",
        "",
    ]
    base = Path(tempfile.mkdtemp(prefix="lad437-"))

    def log(text):
        print(text, file=sys.stderr, flush=True)

    try:
        for git in gits:
            lines += report_git(git, base, port, log) + [""]
    finally:
        server.shutdown()
        shutil.rmtree(base, ignore_errors=True)
    Path(out).write_text("\n".join(lines) + "\n")
    print(out)


if __name__ == "__main__":
    main()
