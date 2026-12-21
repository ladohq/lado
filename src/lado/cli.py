"""Command-line entry point for LADO."""

import argparse
import contextlib
import datetime
import getpass
import json
import os
import select
import shutil
import signal
import subprocess
import sys
import termios
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, TextIO

import lado
from lado import (
    agent_client,
    agent_env,
    artifacts,
    clone,
    flows,
    kits,
    log,
    loop,
    marketplaces,
    projects,
    providers,
    runs,
    runtime,
    scratch,
    state,
    telemetry,
    tmux,
)

# lado.doctor and lado.update are imported by the commands that use them, and
# lado.__version__ is read only when shown: every hook, `lado mcp` and `lado loop` is a
# process of this module, and neither is theirs to pay for.
if TYPE_CHECKING:
    pass

PAGER = ["less", "-R"]  # for a gate's full note
POLL = 1.0  # seconds between two checks that a gate the human is asked about is open
OPEN_ON_HOST = "Open it in your browser on the host."  # `lado ui` in a container
# The commands that do not upgrade an older lado.db first (runtime.migrate_if_safe):
# `lado stop` is what the refusal asks for: it migrates once no session runs.
# `lado doctor` checks the environment as it is, a migration due included; its line on an
# older lado.db names `lado ls` and `lado start`, which must not be here.
# `lado telemetry` keeps its files outside lado.db and reads it only.
# `lado uninstall` shows an older lado.db as it is and stops (so migrates) itself.
# `lado bug-report` reports lado.db's schema as it is, as `lado doctor`.
# `lado model-server probe` asks a server over the network and keeps nothing, lado.db
# untouched; `lado model-server` alone prints its help. Its add, list and remove keep the
# servers in lado.db and migrate, as `lado model` does; so does `lado git-server`, whose
# bare command prints its help. A pair is a command and its subcommand.
NOT_MIGRATING = (
    "stop",
    "doctor",
    "telemetry",
    "uninstall",
    "bug-report",
    ("model-server", "probe"),
    ("model-server", None),
    ("git-server", None),
)


def _check_project_args(args: argparse.Namespace) -> None:
    """`--project ID --repo NAME` go together, and the folder is then the project's
    repository: a usage error (exit 2) for anything else that names a folder."""
    if args.project is None and args.repo is None:
        return
    if args.repo is None:
        args.start_parser.error("--project needs --repo NAME")
    if args.project is None:
        args.start_parser.error("--repo needs --project ID")
    if args.path is not None or args.folder or args.new or args.branch:
        args.start_parser.error(
            "--project takes no folder, git URL or --new: the folder is the project's repository"
        )


def cmd_start(args: argparse.Namespace) -> int:
    if not hasattr(args, "prompt_text"):  # once: a clone calls this again after it
        state.close_home()
        _check_project_args(args)
        telemetry.ask_if_needed()
        args.prompt_text = _read_prompt(args)
    if args.project is None and args.path is None:
        args.path = "."
    if args.new:
        return _start_new(args)
    if args.path is not None and clone.is_url(args.path):
        return _start_clone(args)
    if args.branch:
        args.start_parser.error("--branch needs a git URL")
    if args.folder:
        args.start_parser.error("a second folder needs a git URL")
    try:
        started = runtime.start_session(
            args.path,
            args.name,
            args.permission_mode,
            args.provider,
            args.kit,
            args.without,
            prompt=args.prompt_text,
            project=args.project,
            repo_name=args.repo,
            wait_for_login=args.wait_for_login,
            model=args.model,
        )
    except Exception as exc:
        _sources_warning(unless_in=str(exc))  # a kit not found says it already
        raise
    _sources_warning()
    sess = started.session
    if started.server:
        server = started.server
        print(
            f"lado: started the LADO server for the agents: {server['url']} (pid {server['pid']})"
        )
    if started.resumed:
        count = len(state.list_runs(sess.name, open_only=True))
        runs_told = f"{_open_runs(count)}, the supervisor is told"
        print(f'Resumed session "{sess.name}" in {sess.repo}: {runs_told}.')
        for change in started.changes:
            print(f"  changed {change}")
        for problem in started.problems:
            print(f"lado: {problem}", file=sys.stderr)
    else:
        project = f" (project {sess.project})" if sess.project else ""
        print(f'Started session "{sess.name}" in {sess.repo}{project}')
    if args.prompt_text is not None:
        print("first message: queued for the supervisor")
    if started.chosen:
        print(f"provider: {started.chosen.line()}")
    print(started.lead)
    said = {f"changed {change}" for change in started.changes}
    for warning in started.warnings:
        if warning not in said:
            print(f"lado: {warning}", file=sys.stderr)
    if args.no_attach or not sys.stdout.isatty():
        print(f"Attach with: lado attach {sess.name}")
        return 0
    return _attach(sess.name)


def _read_prompt(args: argparse.Namespace) -> str | None:
    """The first message of `--prompt` or `--prompt-file` (`-`: stdin), checked, before
    anything starts or is cloned; None without either."""
    if args.prompt is not None:
        return runtime.check_prompt(args.prompt)
    if args.prompt_file is None:
        return None
    try:
        if args.prompt_file == "-":
            text = sys.stdin.read()
        else:
            text = Path(args.prompt_file).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise runtime.LadoError(
            f"cannot read the first message from {args.prompt_file}: {error}"
        ) from error
    return runtime.check_prompt(text)


def _start_clone(args: argparse.Namespace) -> int:
    """`lado start <git-url> [<folder>] [--branch NAME]`: check the folder and the new
    session whole (runtime.check_new_session), clone, then start in the clone as `lado
    start <folder>` does."""
    url = args.path
    folder = runtime.full_path(args.folder) if args.folder else str(clone.default_folder(url))
    target = clone.check_target(url, folder)
    if target.state not in clone.CAN_CLONE:
        print(f"lado: {target.text}", file=sys.stderr)
        for line in target.hint.lines() if target.hint else []:
            print(f"lado: {line}", file=sys.stderr)
        if target.state == "same_repo":
            print(f"lado: To start a session in it as it is: lado start {folder}", file=sys.stderr)
        return 1
    _check_new(args, folder, remote=url)
    cancelled = _cloned(
        url, folder, args.branch, lambda shown: clone.clone(url, folder, args.branch, shown)
    )
    if cancelled is not None:
        return cancelled
    args.path, args.folder, args.branch = folder, None, None
    try:
        return cmd_start(args)
    except Exception as exc:
        exc.__notes__ = [*getattr(exc, "__notes__", []), f"the clone stays in {folder}"]
        raise


def _cloned(
    url: str,
    folder: str | Path,
    branch: str | None,
    run: Callable[["_CloneProgress"], object],
) -> int | None:
    """Run a clone of `url` into `folder` (`run`, given the progress to show) with its
    line and git's progress on stderr; the exit code when Ctrl-C, SIGTERM or SIGHUP ended
    it, None once it is done."""
    which = f"branch {branch}" if branch else "the default branch"
    print(f"Cloning {which} of {runtime.public_remote(url)} into {folder}", file=sys.stderr)
    shown = _CloneProgress(sys.stderr)
    try:
        with _ended_by_signals():
            run(shown)
    except KeyboardInterrupt:
        shown.done()  # before the line below, not after it
        print("lado: clone cancelled", file=sys.stderr)
        return 130
    except _Ended as ended:
        try:  # after a SIGHUP no terminal may be left to tell
            shown.done()
            print(f"lado: clone cancelled ({signal.Signals(ended.signum).name})", file=sys.stderr)
        except OSError:
            pass
        return 128 + ended.signum
    finally:
        try:
            shown.done()
        except OSError:
            pass
    return None


def _check_new(args: argparse.Namespace, folder: str, remote: str | None = None) -> None:
    """Refuse the new session `args` would start in `folder` (which may not exist) as its
    start would (runtime.check_new_session; `remote`: the URL a clone there comes from),
    before a clone or a fresh start changes the disk. A stopped session of that name and
    folder (the folder gone) is no new session: `lado start <folder>` resumes it once the
    folder is there, as it always did."""
    old = state.get_session(runtime.slug(args.name or Path(folder).name))
    if old is not None and old.repo == os.path.realpath(folder):
        return
    try:
        runtime.check_new_session(
            folder,
            args.name,
            args.permission_mode,
            args.provider,
            args.kit,
            args.without,
            None,
            args.model,
            remote=remote,
        )
    except Exception as exc:
        _sources_warning(unless_in=str(exc))  # as cmd_start says it
        raise


def _start_new(args: argparse.Namespace) -> int:
    """`lado start --new [<folder>]`: make a new or empty folder a repository with an empty
    first commit (lado.scratch), then start in it as `lado start <folder>` does; the new
    session is checked whole first, as before a clone."""
    if clone.is_url(args.path) or args.folder or args.branch:
        args.start_parser.error("--new takes a folder, not a git URL or a second folder")
    folder = os.path.abspath(os.path.expanduser(args.path))
    name = runtime.slug(args.name or Path(folder).name)
    scratch.check(folder, name)  # the folder's own refusals first, as before
    _check_new(args, folder)
    made = scratch.make(folder, name)
    print(f"Made {folder} a git repository with an empty first commit")
    args.path, args.new = folder, False
    try:
        return cmd_start(args)
    except Exception as exc:
        if scratch.remove_unused(made):
            note = f"removed {folder}, which this start made"
        else:
            note = f"the repository stays in {folder}"
        exc.__notes__ = [*getattr(exc, "__notes__", []), note]
        raise


class _Ended(BaseException):
    """A SIGTERM or SIGHUP during a clone, raised so that the clone's cleanup runs: git runs
    in a session of its own and would go on after lado, into a temporary folder no one
    removes."""

    def __init__(self, signum: int) -> None:
        super().__init__(signum)
        self.signum = signum


@contextlib.contextmanager
def _ended_by_signals():
    def raise_ended(signum, frame):
        raise _Ended(signum)

    before = {sig: signal.signal(sig, raise_ended) for sig in (signal.SIGTERM, signal.SIGHUP)}
    try:
        yield
    finally:
        for sig, handler in before.items():
            signal.signal(sig, handler)


class _CloneProgress:
    """git's progress lines on a stream: on a terminal each line over the one before, the
    last line of each phase kept; elsewhere only that last line."""

    def __init__(self, out: TextIO) -> None:
        self.out, self.tty = out, out.isatty()
        self.last: clone.Progress | None = None

    def __call__(self, progress: clone.Progress) -> None:
        if self.last and progress.phase != self.last.phase:
            self._keep()
        self.last = progress
        if self.tty:
            self.out.write(f"\r{progress.line.strip()}\x1b[K")
            self.out.flush()

    def _keep(self) -> None:
        assert self.last is not None
        self.out.write("\n" if self.tty else f"{self.last.line.strip()}\n")
        self.out.flush()

    def done(self) -> None:
        if self.last:
            self._keep()
            self.last = None


def cmd_kits(args: argparse.Namespace) -> int:
    _sources_warning()
    legacy = kits.legacy_hint()
    if legacy:
        print(f"lado: {legacy}", file=sys.stderr)
    found = kits.available()
    markets = {m.name for m in marketplaces.list_()}
    for kit, shadowed_by in found:
        note = f"  (shadowed by {shadowed_by})" if shadowed_by else ""
        try:
            about = _about(kit.load())
        except kits.KitError as exc:
            about = (
                f"invalid: {exc}"
                if kit.installed and not kit.path.exists()
                else "invalid; see: lado kits check " + str(kit.path)
            )
        row = kit.installed
        origin = f"  from {kit.link()}" if row and row.address else ""
        if row and row.marketplace:
            removed = "" if row.marketplace in markets else ", removed"
            origin += f" (marketplace {row.marketplace}{removed})"
        print(f"{kit.name:<16} {kit.where:<9} {kit.path}{origin}{note}\n  {about}")
    if not found:
        print("No kits found.")
    return 0


def _about(kit: kits.Kit) -> str:
    count = len(kit.unfetched())
    unfetched = f"; {count} pack{'' if count == 1 else 's'} not fetched yet" if count else ""
    return f"{kit.version or '-':<8} {kit.description}{unfetched}"


def cmd_kits_add(args: argparse.Namespace) -> int:
    plan = kits.plan_add(args.spec, args.marketplace, args.pre)
    _warn(plan.warnings)
    _print_plan(plan)
    if plan.needs_confirmation and not args.yes:
        if not sys.stdin.isatty():
            print("lado: not installed: confirm with --yes", file=sys.stderr)
            return 1
        if (_input("Install? [y/N] ") or "").lower() not in ("y", "yes"):
            print("Not installed.")
            return 1
    kit = kits.install(plan)
    source = "" if plan.source == "git" else f" ({plan.source})"
    print(f'Added kit "{kit.name}" {kit.version}{source}: installed, in {kit.path}')
    return 0


def _print_plan(plan: kits.Install) -> None:
    print(f"Kit {plan.name} {plan.kit.version} from {plan.source}: {plan.address}")
    if plan.tag:
        print(f"  version {plan.tag}, commit {plan.commit}")
    servers = ", ".join(kits.mcp_line(mcp) for mcp in plan.mcp.values()) or "none"
    print(f"  MCP servers it starts: {servers}")


def _warn(warnings) -> None:
    for warning in warnings:
        if warning:
            print(f"lado: WARNING: {warning}", file=sys.stderr)


def cmd_kits_update(args: argparse.Namespace) -> int:
    plan = kits.plan_update(args.name, args.tag, args.pre)
    _warn(plan.warnings)
    if plan.current:
        print(kits.current_line(plan))
        return 0
    _print_plan(plan)
    _warn(kits.new_mcp_warnings(plan))
    kit = kits.install(plan)
    print(f'Updated kit "{kit.name}" from {plan.installed} to {plan.tag}: installed, in {kit.path}')
    print(kits.update_line(plan, runtime.kit_users(plan.name).running))
    return 0


def cmd_kits_outdated(args: argparse.Namespace) -> int:
    for row in kits.outdated():
        _warn(row.warnings)
        if row.note:
            about = row.note
        else:
            pre = f"  pre: {row.pre}" if row.pre else ""
            about = f"latest {row.latest or '-'}{pre}"
        print(f"{row.name:<16} {row.installed or '-':<10} {about}")
    return 0


def cmd_marketplaces(args: argparse.Namespace) -> int:
    for market in marketplaces.list_():
        enabled = "enabled" if market.enabled else "disabled"
        updated = market.updated_at or "never"
        print(f"{market.name:<9} {enabled:<9} {marketplaces.url(market)}  updated {updated}")
    return 0


def _kits_count(name: str) -> str:
    count = len(marketplaces.kits(name))
    return f"{count} kit{'' if count == 1 else 's'}"


def cmd_marketplaces_add(args: argparse.Namespace) -> int:
    market = marketplaces.add(args.name, args.url)
    print(f'Added marketplace "{market.name}": {market.url} ({_kits_count(market.name)})')
    return 0


def cmd_marketplaces_remove(args: argparse.Namespace) -> int:
    stay = marketplaces.kits_from(args.name)
    marketplaces.remove(args.name)
    if not stay:
        print(f'Removed marketplace "{args.name}"; kits installed from it stay')
    elif len(stay) == 1:
        print(f'Removed marketplace "{args.name}"; 1 kit installed from it stays: {stay[0]}')
    else:
        print(
            f'Removed marketplace "{args.name}"; {len(stay)} kits installed from it stay: '
            f"{', '.join(stay)}"
        )
    return 0


def cmd_marketplaces_enable(args: argparse.Namespace) -> int:
    market = marketplaces.set_enabled(args.name, args.enable)
    print(f'Marketplace "{market.name}" {"enabled" if market.enabled else "disabled"}')
    return 0


def cmd_marketplaces_update(args: argparse.Namespace) -> int:
    failed = False
    for name, done in marketplaces.update_each([args.name] if args.name else None):
        if isinstance(done, str):
            print(f"lado: {name}: {done}", file=sys.stderr)
            failed = True
            continue
        print(f'Updated marketplace "{name}" ({_kits_count(name)})')
    return 1 if failed else 0


def cmd_kits_remove(args: argparse.Namespace) -> int:
    users = runtime.kit_users(args.name)
    folder = kits.remove(args.name)
    _warn([users.running_line(args.name), users.stopped_line(args.name)])
    if folder.is_dir():
        print(f'Removed kit "{args.name}" (was in {folder}); the folder stays')
    else:
        print(f'Removed kit "{args.name}" (was in {folder}, a folder no longer there)')
    return 0


def cmd_sources(args: argparse.Namespace) -> int:
    """`lado sources` is gone: say what to do instead."""
    print(
        "lado: "
        + (
            kits.migration_hint()
            or "lado sources is gone: install kits with `lado kits add <git-url>[@vX.Y.Z]` "
            "or `lado kits add <folder>`; list skill packs under dependencies.skills of a kit"
        ),
        file=sys.stderr,
    )
    return 1


def _sources_warning(unless_in: str = "") -> None:
    hint = kits.migration_hint()
    if hint and hint not in unless_in:
        print(f"lado: {hint}", file=sys.stderr)


def cmd_kits_show(args: argparse.Namespace) -> int:
    # A kit shown alone works without the kit that brings what it expects.
    env = kits.resolve(args.names, args.without, expected=kits.ASSUME)
    print(env.lead_line())
    for warning in env.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    print("Kits:")
    labels = {}  # (kit, pack) -> the pack's name@ref
    agents_path = _agents_path(env.kits)
    for kit in env.kits:
        print(f"  {kit.name} {kit.version}  ({kit.source})")
        for pack in kit.packs.values():
            labels[kit.name, pack.name] = pack.label
            print(f"    pack {pack.name}: {pack.spec}  {pack.path}")
        if kit.packs and not kit.agents:
            print("    shares its packs with the session (no agents)")
        for name in kit.expects.skills:
            provider = env.shared.get(name)
            found = f"from {provider.kit}" if provider else "no kit here provides it"
            print(f"    expects skill {name}: {found}")
        for name in kit.expects.commands:
            if isinstance(agents_path, agent_env.AgentEnvError):
                where = f"cannot tell: {agents_path}"
            else:
                where = shutil.which(name, path=agents_path) or "not on the agents' PATH"
            print(f"    expects command {name}: {where}")

    def origin(skill: kits.Skill) -> str:
        return f"{labels[skill.kit, skill.pack]} ({skill.kit})" if skill.pack else skill.kit

    print("Agents:")
    for agent in [env.lead, *env.agents.values()]:
        resolved = env.resolve(agent.name)
        flag = "  [lead]" if agent is env.lead else ""
        print(f"  {agent.name}{flag}  from {agent.kit}: {agent.path}")
        skills = ", ".join(f"{s.name} ({origin(s)})" for s in resolved.skills.values()) or "none"
        print(f"    skills{' (all)' if agent.skills is None else ''}: {skills}")
        if agent.read_only:
            print("    read-only: yes")
        for mcp in resolved.mcp.values():
            print(f"    mcp {mcp.name}: {' '.join(mcp.command)}")
    if env.lead_skills():
        print("Lead skills of LADO's built-in supervisor:")
    for lead_skill in env.lead_skills():
        source = env.kit_supervisors[lead_skill.kit]
        print(f"  {lead_skill.name}  from {lead_skill.kit}: {source.path}")
        named = ", ".join(f"{s.name} ({origin(s)})" for s in lead_skill.skills.values())
        print(f"    skills: {named or 'none'}")
        if lead_skill.missing_mcp:
            print(f"    mcp not available: {', '.join(lead_skill.missing_mcp)}")
    print("Skills:")
    where = {kit.name: kit.where for kit in env.kits}
    for skill in env.all_skills():
        print(f"  {skill.name}  from {origin(skill)} ({where[skill.kit]}): {skill.path}")
    if env.flows:
        print("Flows:")
    for flow in env.flows.values():
        print(f"  {flow.name}  from {flow.kit} ({where[flow.kit]}): {flow.path}")
        print(f"    {flow.description}")
        for step in flow.states.values():
            if step.kind != flows.WORK:
                continue
            if step.agent == kits.LEAD:
                who = f"the lead ({env.lead.name} of kit {env.lead.kit})"
            elif step.agent in env.agents:
                who = f"{step.agent} ({env.agents[step.agent].kit})"
            else:
                who = f"{step.agent} (no such role in this session)"
            print(f"    {step.name}: {who}")
    if env.without:
        print(f"Switched off: {', '.join(env.without)}")
    return 0


def cmd_kits_check(args: argparse.Namespace) -> int:
    target = Path(args.kit)
    try:
        # A folder may be any kit, e.g. a kit at the root of its repository; with --tag,
        # what `lado kits add <address>@<tag>` would say of it.
        if target.is_dir():
            spec = f"{args.kit}@{args.tag}" if args.tag is not None else args.kit
            kit = kits.load_release(target, spec, args.tag)
        else:
            kit = kits.find(args.kit).release(args.tag)
        env = kits.resolve([kit], expected=kits.ASSUME)
        problems = kits.lint(kit)
        doubts = kits.warnings(kit)
    except kits.KitError as exc:
        print(exc, file=sys.stderr)
        return 1
    for doubt in doubts:
        print(f"warning: {doubt}", file=sys.stderr)
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        return 1
    skills = len(env.all_skills())
    counts = f"{len(env.agents)} agents, {skills} skills, {len(kit.packs)} packs"
    print(f"{kit.name}: OK ({counts} and {len(env.flows)} flows)")
    if read_only := [a.name for a in kit.agents.values() if a.read_only]:
        print(f"read-only roles: {', '.join(read_only)}")
    if kit.expects.skills:
        print(f"expects skills: {', '.join(kit.expects.skills)}")
    if kit.expects.commands:
        print(f"expects commands: {', '.join(kit.expects.commands)}")
    # Checked where the kit is, which need not be where it runs (a marketplace's CI).
    for _, name in kits.missing_commands([kit], os.environ.get("PATH", os.defpath)):
        print(
            f'warning: kit "{kit.name}" expects command "{name}", which is not on this '
            "process's PATH; a session refuses to start without it",
            file=sys.stderr,
        )
    return 0


def _agents_path(kits_: list[kits.Kit]) -> str | agent_env.AgentEnvError | None:
    """The agents' PATH, as a launch resolves it, when a kit expects commands; why it
    cannot be told, else."""
    if not any(kit.expects.commands for kit in kits_):
        return None
    try:
        return agent_env.resolve().get("PATH", os.defpath)
    except agent_env.AgentEnvError as exc:
        return exc


def cmd_ls(args: argparse.Namespace) -> int:
    from lado import model_settings

    _unfinished_update()
    sessions = state.list_sessions()
    if not sessions:
        print("No sessions. Start one with: lado start <repo>")
    for sess in sessions:
        loop_down = (
            "  (session loop not running: unconfirmed messages are not retried; "
            f"run `lado attach {sess.name}` to restart it; "
            f"see {state.home() / 'loop.log'})"
        )
        if runtime.passes_in_server(sess):
            loop_down = (
                "  (the LADO server does not run this session's passes: unconfirmed messages "
                f"are not retried; run `lado attach {sess.name}` to start it; "
                f"see {state.home() / 'server.log'})"
            )
        status = runtime.session_status(sess)
        alive = {
            runtime.SessionStatus.RUNNING: "",
            runtime.SessionStatus.STOPPED: "  (stopped)",
            runtime.SessionStatus.TMUX_GONE: "  (tmux session is gone)",
            runtime.SessionStatus.LOOP_DOWN: loop_down,
        }[status]
        foreign = runtime.foreign_socket(sess)
        if foreign and status in (runtime.SessionStatus.RUNNING, runtime.SessionStatus.LOOP_DOWN):
            alive = f"  (tmux socket {foreign}){alive}"
        title = f' "{sess.title}"' if sess.title else ""
        project = f"  project {sess.project}" if sess.project else ""
        print(f"{sess.name}{title}  {sess.repo}{project}{alive}")
        since = state.status_since(sess.name)
        now = datetime.datetime.now(datetime.timezone.utc)
        reasons = runtime.status_reasons(sess.name)
        for agent in state.list_agents(sess.name):
            when = since.get(agent.name)
            took = format_duration((now - when).total_seconds()) if when else "-"
            line = f"  {agent.name:<12} {agent.role:<10} {agent.provider:<8} {agent.status:<10}"
            model = model_settings.model_name(agent) or "-"
            print(f"{line} {took:<6}  {model:<18} {agent.branch or ''}".rstrip())
            if agent.name in reasons:
                print(f"    {agent.status}: {reasons[agent.name]}")
        run_since = state.run_since(sess.name)
        for run in state.list_runs(sess.name, open_only=True):
            when = run_since.get(run.name)
            took = format_duration((now - when).total_seconds()) if when else "-"
            print(f"  run {run.name}  {run.state}  {runs.now(run)}  {took}")
            gate = state.open_gate(sess.name, run.name)
            if gate:
                print(f"    gate #{gate.id} waiting: {gate.question}")
    from lado import update

    available = update.available_line(update.check())  # a failed check: in `lado doctor`
    if available:
        print(available)
    return 0


def cmd_update(args: argparse.Namespace) -> int:
    # Everything the update needs from LADO is imported before the installer replaces it
    # (self_update imports the rest), and the version read (lado caches it).
    from lado import self_update

    if not args.id:
        return _update(args)
    # The UI waits for a result of its id: one that ends before it starts says why. A
    # refusal by a running update leaves that update's result alone.
    try:
        return _update(args)
    except self_update.UpdateRefused:
        raise
    except Exception as exc:
        self_update.not_started(args.id, args.version or "", str(exc))
        raise


def _update(args: argparse.Namespace) -> int:
    from lado import self_update, update

    current = lado.__version__
    installer = update.installer()
    refused = self_update.refusal(installer)
    if refused and refused.kind == self_update.RUNNING:
        raise self_update.UpdateRefused(refused.why)
    if refused and refused.kind != self_update.NO_INSTALLER:
        raise runtime.LadoError(refused.why)
    _unfinished_update()
    try:
        index = update.fetch_index()
    except (OSError, ValueError) as exc:
        raise runtime.LadoError(f"cannot look up LADO's versions on PyPI: {exc}") from exc
    if args.version:
        to = update.release(index, args.version)
        if to is None:
            raise runtime.LadoError(f"PyPI has no LADO {args.version}; nothing was stopped")
    else:
        to = update.offered(index, current)
        if to is None or not update.newer(to.version, current):
            return _nothing_to_do(args, f"LADO {current} is the latest version.")
    if update.same(to.version, current):
        return _nothing_to_do(args, f"LADO {current} is installed already.")
    plan = self_update.plan(to, index)
    say = _quiet if args.id else print
    self_update.print_plan(plan, say)
    if installer is None:
        self_update.print_by_hand(plan, say)
        if args.id:
            raise runtime.LadoError(refused.why)
        return 1
    if not args.yes:
        if not sys.stdin.isatty():
            print("lado: not updated: confirm with --yes", file=sys.stderr)
            return 1
        if (_input("Update? [y/N] ") or "").lower() not in ("y", "yes"):
            print("Not updated.")
            return 1
    return self_update.run(plan, say, args.id)


def cmd_uninstall(args: argparse.Namespace) -> int:
    # Everything the uninstall needs is imported before the program's remover runs.
    from lado import uninstall

    _human_only("uninstall")
    found = uninstall.plan(keep_data=args.keep_data)
    uninstall.print_plan(found)
    if args.dry_run:
        return 0
    if not args.yes:
        if not sys.stdin.isatty():
            print("lado: not uninstalled: confirm with --yes", file=sys.stderr)
            return 1
        if (_input("Uninstall? [y/N] ") or "").lower() not in ("y", "yes"):
            print("Not uninstalled.")
            return 1
    return uninstall.run(found)


def _nothing_to_do(args: argparse.Namespace, said: str) -> int:
    """No update to run: said on the terminal, or for the UI's update (`--id`) the reason
    its result gives."""
    if args.id:
        raise runtime.LadoError(said.rstrip("."))
    print(said)
    return 0


def _quiet(*args, **kwargs) -> None:
    """The `say` of an update the UI server started: its lines go only to update.log."""


def _unfinished_update() -> None:
    """Say which sessions an update that did not finish left stopped, and how to resume
    them."""
    from lado import self_update

    line = self_update.unfinished()
    if line:
        print(line, file=sys.stderr)


def _human_only(command: str) -> None:
    """Agents have LADO_AGENT set: they must not answer for the human."""
    agent = os.environ.get("LADO_AGENT")
    if agent:
        raise runtime.LadoError(f'lado {command} is for the human; agent "{agent}" cannot use it')


def cmd_flow_set(args: argparse.Namespace) -> int:
    _human_only("flow-set")
    before = state.get_run(args.session, args.run)
    run = runs.force(args.session, args.run, args.state, args.reason)
    print(f"{run.name}: {before.state} -> {run.state} ({runs.now(run)})")
    return 0


def cmd_answer(args: argparse.Namespace) -> int:
    _human_only("answer")
    named = state.get_session(args.session) if args.session else None
    if named and named.stopped_at:
        runtime.running_session(named.name)  # says it is stopped and how to resume it
    if args.option:
        _answer(args.session, args.gate, args.option, args.comment)
        return 0
    if args.gate:
        try:
            first = runs.find_gate(args.session, args.gate)
        except runtime.LadoError as exc:
            # E.g. a popup for a gate answered meanwhile: on with the session's gates.
            print(f"lado: {exc}")
            first = None
    else:
        first = None
    session, answered, failed = args.session, False, 0
    # A stopped session's gates wait for its resume: its runs have no agents to go on with.
    stopped = {s.name for s in state.list_sessions() if s.stopped_at}
    unreadable: set[int] = set()  # gates of runs whose flow cannot be read: shown once
    while True:
        gates = [first] if first else state.open_gates(session)
        gates = [g for g in gates if g.session not in stopped and g.id not in unreadable]
        first = None
        if not gates:
            print("No more open gates." if answered else "No open gates.")
            return failed
        gate = gates[0] if len(gates) == 1 else _pick(gates)
        if gate is None:
            return failed
        try:
            reads = runs.gate_reads(gate)
        except runs.SnapshotError as exc:
            problem = (
                f"Gate #{gate.id} cannot be answered: {exc}. It stays open; the supervisor can"
                " cancel the run with flow_cancel."
            )
            _show_gate(gate, None, problem)
            unreadable.add(gate.id)
            continue  # with the gates asked about before it, of all sessions or of one
        session = gate.session  # then the session's other open gates: a popup asks them all
        # -m is for the first gate only, also when that one is answered elsewhere.
        comment, args.comment = args.comment, None
        try:
            option = _choose(gate, reads)
            if option is not None and comment is None:
                comment = _input("Comment for the next step (Enter for none): ", gate)
            if option is None or comment is None:
                print(f"Gate #{gate.id} stays open.")
                return failed
            _answer(gate.session, str(gate.id), option, comment)
            answered = True
        except NotWanted:
            closed = state.get_gate(gate.id)
            print(
                f"Gate #{gate.id} was answered elsewhere: {closed.answer} by {closed.answered_by}"
            )
            answered = True
        except runtime.LadoError as exc:
            print(f"lado: {exc}")
            failed = 1
            first = gate if state.get_gate(gate.id).answer is None else None


def _answer(session: str, ref: str, option: str, comment: str | None) -> None:
    print(runs.answer_text(session, ref, option, comment))


class NotWanted(Exception):
    """What the human was asked for is no longer wanted: e.g. the gate was answered in the
    UI or in another `lado answer`."""


def _input(prompt: str, gate: state.Gate | None = None) -> str | None:
    """A line the human typed; None when they end the input or press Ctrl-C. While asked
    about `gate` on a terminal, NotWanted when the gate is answered elsewhere."""
    try:
        if gate is None or not sys.stdin.isatty():
            return input(prompt).strip()
        print(prompt, end="", flush=True)
        return read_line_while(sys.stdin, lambda: state.get_gate(gate.id).answer is None)
    except (EOFError, KeyboardInterrupt):
        print()
        return None


def read_line_while(stdin: TextIO, wanted: Callable[[], bool]) -> str:
    """A line typed on the terminal `stdin`, checking every POLL seconds that it is still
    wanted. When it is not, what was typed so far is dropped, so it does not go to the next
    prompt, and NotWanted is raised."""
    while True:
        ready, _, _ = select.select([stdin], [], [], POLL)
        if ready:
            line = stdin.readline()
            if not line:
                raise EOFError
            return line.strip()
        if not wanted():
            termios.tcflush(stdin, termios.TCIFLUSH)
            print()
            raise NotWanted


def _pick(gates: list[state.Gate]) -> state.Gate | None:
    print("Open gates:")
    for n, gate in enumerate(gates, 1):
        print(f"  {n}) #{gate.id} {gate.session} {gate.run} at {gate.state}: {gate.question}")
    while True:
        picked = _input("Which one? (number, Enter to quit): ")
        if not picked:
            return None
        if picked.isdigit() and 1 <= int(picked) <= len(gates):
            return gates[int(picked) - 1]


def _choose(gate: state.Gate, reads: list[str]) -> str | None:
    """The option the human picks for the gate, by number or name; None to leave it. The
    note shows as its summary with its artifacts, then a line per artifact the gate
    `reads`; when there is more, "v" shows all of it in a pager. Each show reads the
    artifacts' latest records anew: they may change while the gate is open; and so is the
    gate, for the lead's recommendation."""
    full_note = gate.note_body.strip() != "" or bool(reads) or gate.attachments > 0
    # The lead's recommendation is "v"'s too, also while it is prepared.
    full_note = full_note or gate.recommendation_state in (state.REC_ASKED, state.REC_GIVEN)
    v = ", v for the full note" if full_note else ""
    _show_gate(gate, reads)
    while True:
        chosen = _input(f"Answer (number or name{v}, Enter to leave it open): ", gate)
        if not chosen:
            return None
        if full_note and chosen.lower() == "v":
            gate = state.get_gate(gate.id) or gate
            _page(_full_gate(gate, reads))
            gate = state.get_gate(gate.id) or gate
            _show_gate(gate, reads)
            continue
        if chosen.isdigit() and 1 <= int(chosen) <= len(gate.options):
            return gate.options[int(chosen) - 1]
        try:
            return runs.canonical_option(gate, chosen)
        except runtime.LadoError as exc:
            print(f"lado: {exc}")


def _full_gate(gate: state.Gate, reads: list[str]) -> str:
    """What "v" shows: the note in full, each of its artifacts as attached, then each
    artifact the gate reads as of its latest record; an artifact by its content when it is
    text, else by its type and size."""
    parts = [f"Note: {gate.note}\n\n{gate.note_body.strip()}".rstrip() + "\n"]
    if gate.recommendation_state == state.REC_GIVEN:
        parts.append(f"Supervisor's recommendation:\n\n{gate.recommendation.strip()}\n")
    try:
        attached = runs.gate_attachments(gate)
    except artifacts.STORE_ERRORS as exc:
        parts.append(f"Its artifacts cannot be read now: {exc}\n")
        attached = []
    for one in attached:
        parts.append(
            _artifact_text(one.artifact.full_name, lambda one=one: (one.artifact, one.record))
        )
    for name in reads:
        latest = lambda name=name: artifacts.latest(gate.session, gate.run, name)  # noqa: E731
        parts.append(_artifact_text(artifacts.full_name(gate.run, name), latest))
    return "\n".join(parts)


def _artifact_text(name: str, load: Callable[[], tuple | None]) -> str:
    """An artifact as "v" shows it: its line, then its content when it is text, else its
    type and size; what the store cannot read is said in its line."""
    try:
        found = load()
        line = artifacts.record_line(name, found)
        if found is None:
            return f"{line}\n"
        record = found[1]
        if not artifacts.is_text(record.media_type):
            return f"{line}\n\n({record.media_type}, {record.size} bytes: not text)\n"
        text = artifacts.content(record).decode(errors="replace").rstrip()
    except artifacts.STORE_ERRORS as exc:
        return f"{name}: cannot be read now: {exc}\n"
    return f"{line}\n\n{text}\n"


def _show_gate(gate: state.Gate, reads: list[str] | None, problem: str | None = None) -> None:
    """The gate's question, the note that led to it with its artifacts, and a line per
    artifact the gate reads (none of the note's: `runs.gate_reads`); a gate whose run's
    flow cannot be read, with its problem instead and no options."""
    print(f"\nGate #{gate.id}, session {gate.session}, run {gate.run} at {gate.state}:")
    print(gate.question)
    lines = len(gate.note_body.strip().splitlines())
    more = f" (v: the full note, {lines} more line{'' if lines == 1 else 's'})" if lines else ""
    if gate.note:
        print(f"Note: {gate.note}{more}")
    try:
        listed = runs.gate_artifacts(gate)
    except artifacts.STORE_ERRORS as exc:
        listed = f"Its artifacts cannot be read now: {exc}"
    if listed:
        print(listed)
    for line in _recommendation_lines(gate):
        print(line)
    if problem:
        print(problem)
        return
    if reads:
        print("Artifacts it reads:")
        for name in reads:
            print(f"  {runs.read_line(gate, name)}")
    print("Options:")
    for n, option in enumerate(gate.options, 1):
        mark = RECOMMENDED_MARK if option == gate.recommended_choice else ""
        print(f"  {n}) {option}{mark}")


RECOMMENDED_MARK = "   ← supervisor recommends"


def _recommendation_lines(gate: state.Gate) -> list[str]:
    """The lead's recommendation on the gate as `lado answer` shows it: its head with the
    option and a disagreement, and its first line; "v" shows the rest. While it is asked,
    or when none was given, a line that says so; nothing when it was never asked."""
    if gate.recommendation_state == state.REC_ASKED:
        return ["Supervisor is preparing a recommendation… (v shows it once it is given)"]
    if gate.recommendation_state == state.REC_MISSING:
        return ["The supervisor gave no recommendation."]
    if gate.recommendation_state != state.REC_GIVEN:
        return []
    head = (
        f"Supervisor recommends: {gate.recommended_choice}"
        if gate.recommended_choice
        else "Supervisor's recommendation:"
    )
    if gate.recommendation_disagrees:
        head += f" (disagrees with {runs.recommendation_by(gate) or 'the step'})"
    first, *rest = gate.recommendation.strip().splitlines() or [""]
    if rest:
        head += f" (v: the full text, {len(rest)} more line{'' if len(rest) == 1 else 's'})"
    return [head, f"  {first}"]


def _page(text: str) -> None:
    """Show `text` in the pager, or print it when there is none."""
    pager = shutil.which(PAGER[0])
    if pager is None:
        print(text, end="")
        return
    subprocess.run([pager, *PAGER[1:]], input=text, text=True, check=False)


def format_duration(seconds: float) -> str:
    """A short duration: 45s, 12m, 3h05m, 2d4h (rounded down, never negative)."""
    s = max(0, int(seconds))
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m"
    if s < 86400:
        return f"{s // 3600}h{s % 3600 // 60:02d}m"
    return f"{s // 86400}d{s % 86400 // 3600}h"


def cmd_log(args: argparse.Namespace) -> int:
    log.show(args.session, args.agent, args.n, args.follow)
    return 0


def cmd_attach(args: argparse.Namespace) -> int:
    name = args.name
    if name is None:
        sessions = [s for s in state.list_sessions() if not s.stopped_at]
        if len(sessions) != 1:
            print("Name the session: lado attach <name> (see lado ls)", file=sys.stderr)
            return 1
        name = sessions[0].name
    sess = state.get_session(name)
    # On the socket the session recorded, whatever the shell's; a name with no row, or a
    # session that recorded none, on the shell's.
    with runtime.on_its_socket(sess):
        if sess and not sess.stopped_at and tmux.has_session(name):
            try:
                # Its passes: a `lado loop`, or the server for a session that runs them
                # there, started past its throttle: the human asked.
                loop.ensure(name, force=True)
                if not runtime.passes_in_server(sess) and (
                    os.environ.get(agent_client.MODE_VARIABLE) == agent_client.SERVER
                ):
                    # Its agents reach LADO through the server: started, not waited for,
                    # and not while one runs, whose lock a forced start would wait out.
                    # The shell's own variable, not the launch's default: a session whose
                    # passes are not in the server ran `inprocess` (or before LADO
                    # recorded its mode), and an unset shell starts no server for it.
                    from lado import server_start
                    from lado.server import run as server_run

                    if server_run.running() is None:
                        server_start.start("cli:attach", force=True, folder=state.home())
            except OSError as error:  # the session's window still opens
                print(f"lado: warning: cannot start the LADO server: {error}", file=sys.stderr)
        return _attach(name)


def cmd_stop(args: argparse.Namespace) -> int:
    if bool(args.name) == args.all:
        raise runtime.LadoError("lado stop takes a session's name or --all")
    if args.name:
        _print_stopped(args.name, runtime.stop_session(args.name))
        return 0
    if runtime.sessions_without_socket():
        print(
            "Sessions started before LADO recorded their tmux socket are looked for on tmux "
            f'socket "{tmux.socket()}" only.'
        )
    stopped = []
    runtime.stop_all(lambda name, each: stopped.append(_print_stopped(name, each)))
    if not stopped:
        print("No session runs.")
    return 0


def _print_stopped(name: str, stopped: runtime.Stopped) -> None:
    n = stopped.dropped
    dropped = f"; {n} undelivered message{'' if n == 1 else 's'} dropped" if n else ""
    q = stopped.questions
    questions = f"; {q} open question{'' if q == 1 else 's'} closed" if q else ""
    sess = state.get_session(name)
    foreign = runtime.foreign_socket(sess)
    where = f" (tmux socket {foreign})" if foreign else ""
    print(f'Stopped session "{name}"{where}{dropped}{questions}.')
    _kept(runtime.session_worktrees(sess.repo, name), "kept")
    print(
        "History, open runs and gates are kept: lado start resumes the session, "
        f"lado forget {name} drops them."
    )


def cmd_forget(args: argparse.Namespace) -> int:
    forgotten = runtime.forget_session(args.session, args.force)
    n = forgotten.artifacts
    removed = f"; removed {n} artifact{'' if n == 1 else 's'}" if n else ""
    dropped = f"; dropped open runs: {', '.join(forgotten.runs)}" if forgotten.runs else ""
    print(f'Forgot session "{args.session}" and its history{removed}{dropped}.')
    _kept(forgotten.worktrees, "left on disk:")
    return 0


def cmd_title(args: argparse.Namespace) -> int:
    if args.text is None and not args.clear:
        session = state.get_session(args.session)
        if not session:
            raise runtime.NoSuchSession(f'unknown session "{args.session}"')
        print(session.title or f"{session.name} has no title")
        return 0
    _human_only("title")
    title = runtime.set_title(args.session, None if args.clear else args.text)
    print(f'{args.session}: title "{title}"' if title else f"{args.session} has no title")
    return 0


NOT_FOUND = "  (folder not found)"


def _project_folder(folder: Path, found: bool) -> str:
    return f"{folder}{'' if found else NOT_FOUND}"


def _open_runs(count: int) -> str:
    return f"{count} open run{'' if count == 1 else 's'}"


def _print_repositories(id: str) -> None:
    """`lado project show`'s repositories, by name, with the links of its folder, which are
    none, marked so the human sees where such a repository went."""
    found = projects.repositories(id)
    links = projects.links(id)
    if not found and not links:
        print("  repositories: none")
        return
    print("  repositories:")
    width = max(len(name) for name in [r.name for r in found] + [name for name, _ in links])
    branches = max((len(r.branch or "(detached)") for r in found), default=0)
    lines = [
        (r.name, f"{r.branch or '(detached)':<{branches}}  {r.remote or '(no remote)'}")
        for r in found
    ]
    lines += [
        (name, f"(a link to {target}: clone it into {projects.folder(id)} instead)")
        for name, target in links
    ]
    for name, rest in sorted(lines):
        print(f"    {name:<{width}}  {rest}")


def _print_variables(id: str) -> None:
    """`lado project show`'s variables, by name, each value on one line."""
    found = projects.variables(id)
    if not found:
        print("  variables: none")
        return
    print("  variables:")
    width = max(len(name) for name in found)
    for name, value in found.items():
        shown = value.replace("\n", "\\n").replace("\r", "\\r")
        print(f"    {name:<{width}}  {shown}")


def _print_secrets(id: str) -> None:
    """`lado project show`'s secrets, by name only: no file is opened."""
    found = projects.secrets(id)
    if not found:
        print("  secrets: none")
        return
    print("  secrets:")
    for name in found:
        print(f"    {name}")


def _print_variable_change(
    id: str, running: list[str], gets: str = "get it", name: str = ""
) -> None:
    """Who gets a project variable's change: the agents started from now on; none for a
    GitHub or GitLab variable (`name`), which no agent gets from a project (lado.agent_env)."""
    from lado import agent_env

    if name in agent_env.GITHUB_VARIABLES:
        print(
            f"{name} is not given to agents: github.com and GitHub Enterprise take their "
            "token from Settings → Git servers."
        )
        return
    if name in agent_env.GITLAB_VARIABLES:
        print(
            f"{name} is not given to agents: a GitLab takes its token from Settings → Git servers."
        )
        return
    if running:
        print(
            f"Agents started from now on {gets}; running sessions of {id} keep the old "
            f"environment until restarted: {projects.names(running)}"
        )
    else:
        print(f"Agents started from now on {gets}.")


def _secret_value(args: argparse.Namespace) -> str:
    """The value of `lado project set --secret`: asked once without echo on a terminal,
    else the whole of stdin with one line break at its end dropped. Never from argv, where
    ps and the shell's history keep it; nothing read for an unknown project."""
    if args.value is not None:
        raise runtime.LadoError(
            "a secret's value is never given on the command line (ps and the shell's history "
            f"keep it); run lado project set {args.id} {args.name} --secret and type it, or "
            "pipe it in"
        )
    projects.get(args.id)
    return _read_secret(f"Value of {args.name} (not shown): ")


def _read_secret(prompt: str) -> str:
    """A secret asked once with `prompt` without echo on a terminal, else the whole of
    stdin (up to agent_env.MAX_VALUE and a line break, and a little more for its reader to
    refuse) with one line break at its end dropped; "" for Ctrl-D at the prompt."""
    if sys.stdin.isatty():
        try:
            return getpass.getpass(prompt)
        except EOFError:  # Ctrl-D at the prompt: no value, refused as an empty one
            print(file=sys.stderr)  # the prompt's line ends
            return ""
    # Over the limit by more than a line break is refused whole (projects.check_secret).
    data = sys.stdin.buffer.read(agent_env.MAX_VALUE + 3)
    for end in (b"\r\n", b"\n"):
        if data.endswith(end):
            data = data[: -len(end)]
            break
    return data.decode("utf-8", "surrogateescape")  # no UTF-8: refused by its rule


# What `lado project set` does not take may be a secret (`-abc --secret`, a dashed value
# argparse leaves over, `--secret=abc`, `--help=abc`): refused without it, where argparse
# would quote it.
_PROJECT_SET_TAKES_NO_MORE = (
    "lado project set takes <id> <NAME>, a value and --secret, nothing more; a value starting "
    "with - goes after -- (lado project set <id> <NAME> -- -v); a secret's value is never "
    "given on the command line (ps and the shell's history keep it): run lado project set "
    "<id> <NAME> --secret and type it, or pipe it in"
)


class _QuietParser(argparse.ArgumentParser):
    """A parser whose refusals may name a secret: given a `refusal`, its errors print its
    usage and that fixed text, exit 1, and `main` sends it the words argparse leaves over
    (the default `quiet_parser`); without one, argparse's own errors."""

    def __init__(self, *args, refusal: str | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.refusal = refusal

    def error(self, message: str):
        if self.refusal is None:
            return super().error(message)  # exits 2
        self.print_usage(sys.stderr)
        self.exit(1, f"lado: {self.refusal}\n")


def cmd_project(args: argparse.Namespace) -> int:
    """`lado project <command>`: the human's projects (lado.projects); agents only read."""
    if args.sub in ("create", "rename", "delete", "set", "unset"):
        _human_only(f"project {args.sub}")
    if args.sub == "set" and args.secret:
        running = projects.set_secret(args.id, args.name, _secret_value(args))
        print(f"Set secret {args.name} in project {args.id}.")
        _print_variable_change(args.id, running, name=args.name)
        return 0
    if args.sub == "set":
        if args.value is None:
            raise runtime.LadoError(
                f"lado project set {args.id} {args.name} needs a value; for a secret: lado "
                f"project set {args.id} {args.name} --secret"
            )
        running = projects.set_variable(args.id, args.name, args.value)
        print(f"Set {args.name} in project {args.id}.")
        _print_variable_change(args.id, running, name=args.name)
        return 0
    if args.sub == "unset":
        running = projects.unset(args.id, args.name)
        print(f"Removed {args.name} from project {args.id}.")
        _print_variable_change(args.id, running, "do not get it")
        return 0
    if args.sub == "list":
        listed = projects.listed()
        if not listed:
            print("No projects. Make one with: lado project create <id>")
            return 0
        ids = max(len(p.id) for p, _, _ in listed)
        titles = max(len(p.title or p.id) for p, _, _ in listed)
        for project, folder, found in listed:
            title = project.title or project.id
            print(f"{project.id:<{ids}}  {title:<{titles}}  {_project_folder(folder, found)}")
    elif args.sub == "create":
        made = projects.create(args.id, args.title)
        title = f' "{made.title}"' if made.title else ""
        print(f"Made project {made.id}{title}: {projects.folder(made.id)}")
    elif args.sub == "show":
        project = projects.get(args.id)
        folder = projects.folder(project.id)
        made = datetime.datetime.fromisoformat(project.created_at).replace(
            tzinfo=datetime.timezone.utc
        )
        print(f'{project.id} "{project.title}"' if project.title else project.id)
        print(f"  folder:  {_project_folder(folder, folder.is_dir())}")
        print(f"  made:    {made.astimezone():%Y-%m-%d %H:%M}")
        from lado import commit_authors

        author = commit_authors.project(project.id)
        print(f"  author:  {commit_authors.text(author) if author else '-'}")
        _print_repositories(project.id)
        _print_variables(project.id)
        _print_secrets(project.id)
    elif args.sub == "rename":
        title = projects.rename(args.id, args.title)
        print(f'{args.id}: title "{title}"' if title else f"{args.id}: no title")
    else:
        found = projects.deletion(args.id)  # refused while a session is not stopped
        _print_preview(found.sessions, found.path, found.unpushed)
        projects.delete(args.id, args.yes)
        print(f"Deleted project {args.id}")
    return 0


PROJECT_AUTHOR_SET = "Agents of project {id} commit as {author}."
PROJECT_AUTHOR_NONE = (
    "Project {id} has no commit author{now}: its agents commit as LADO's or a git server's."
)
# With nobody else to sign (lado.commit_authors.unsigned): in all its places, in some.
PROJECT_AUTHOR_NOBODY = (
    "Project {id} has no commit author{now}, and nobody else signs its agents' commits: they "
    "cannot commit."
)
PROJECT_AUTHOR_SOME = (
    "Project {id} has no commit author{now}: its agents cannot commit in {repos} (nobody signs "
    "there)."
)
PROJECT_AUTHOR_HINT = (
    'Set one: lado project author {id} --name "Your Name" --email you@example.com, or '
    "LADO's in Settings → Git servers."
)


def _project_author_none(id: str, now: str) -> tuple[list[str], bool]:
    """The lines of a project without its own author, and whether nobody signs in any of its
    places: its repositories, named by folder, else its folder (a server's author goes by a
    repository's remote)."""
    named = {str(r.path): r.name for r in projects.repositories(id)}
    places = list(named) or [str(projects.folder(id))]
    unsigned = _unsigned(places, id)
    if not unsigned:
        return [PROJECT_AUTHOR_NONE.format(id=id, now=now)], False
    if len(unsigned) == len(places):
        first = PROJECT_AUTHOR_NOBODY.format(id=id, now=now)
    else:
        repos = ", ".join(named[path] for path in unsigned)
        first = PROJECT_AUTHOR_SOME.format(id=id, now=now, repos=repos)
    return [first, PROJECT_AUTHOR_HINT.format(id=id)], True


def cmd_project_author(args: argparse.Namespace) -> int:
    """`lado project author <id> [--name N --email E | --clear]`: set, clear or show the
    project's commit author (lado.commit_authors); a change is the human's alone. Exit 1
    for an unknown project or a refusal, 2 for a half author."""
    from lado import commit_authors, git_servers

    if _half_author(args):
        return 2
    changes = args.clear or args.name is not None
    if changes:
        _human_only("project author")
    project = projects.get(args.id)  # an unknown project: refused before anything
    nobody = False
    try:
        if args.clear:
            commit_authors.clear_project(project.id)
            lines, nobody = _project_author_none(project.id, " now")
        elif args.name is not None:
            author = commit_authors.set_project(project.id, args.name, args.email)
            if author is None:  # deleted meanwhile
                raise projects.NoSuchProject(f'unknown project "{project.id}"')
            text = commit_authors.text(author)
            lines = [PROJECT_AUTHOR_SET.format(id=project.id, author=text)]
        else:
            author = commit_authors.project(project.id)
            if author is not None:
                lines = [commit_authors.text(author)]
            else:
                lines, _ = _project_author_none(project.id, "")
    except git_servers.Refused as exc:
        return _refused(exc)
    if changes:
        lines.append(_restart(nobody))
    print("\n".join(lines))
    return 0


def cmd_project_repo(args: argparse.Namespace) -> int:
    """`lado project repo add|remove`: the human adds a repository to a project by a clone
    or from scratch, or removes one (lado.projects); never an agent."""
    _human_only(f"project repo {args.repo_sub}")
    if args.repo_sub == "remove":
        return _remove_repo(args)
    usage = args.repo_parser.error
    if args.url is not None and args.new is not None:
        usage("a git URL or --new, not both")
    if args.url is None and args.new is None:
        usage("give a git URL or --new NAME")
    if args.new is not None:
        if args.name is not None or args.branch is not None:
            usage("--name and --branch go with a git URL, not --new")
        name, target = args.new, projects.add_new(args.id, args.new).path
        print(f"Made {target} a git repository with an empty first commit")
    else:
        if not clone.is_url(args.url):
            usage(f"{args.url} is not a git URL")
        name = args.name if args.name is not None else clone.default_folder(args.url).name
        target = projects.new_repo_folder(args.id, name)  # refused before the clone's line
        cancelled = _cloned(
            args.url,
            target,
            args.branch,
            lambda shown: projects.add_clone(args.id, args.url, name, args.branch, shown),
        )
        if cancelled is not None:
            return cancelled
    print(f"Added repository {name} to project {args.id}: {target}")
    print(f"Start a session in it: lado start --project {args.id} --repo {name}")
    return 0


def _print_preview(
    sessions: list[tuple[str, int, str | None]], folder: Path, unpushed: list[str]
) -> None:
    """What deleting a project or removing a repository loses: the sessions it forgets and
    the work in `folder` not on the remote."""
    if sessions:
        shown = [
            (f"{name} ({_open_runs(runs)})" if runs else name)
            + (" (no project)" if project is None else "")
            for name, runs, project in sessions
        ]
        print(f"Sessions to forget: {', '.join(shown)}")
    if unpushed:
        print(f"Unpushed work in {folder}:")
        for line in unpushed:
            print(f"  {line}")


def _remove_repo(args: argparse.Namespace) -> int:
    found = projects.removal(args.id, args.name)  # refused while a session there runs
    _print_preview(found.sessions, found.path, found.unpushed)
    projects.remove_repo(args.id, args.name, args.yes)
    if found.kind == "link":
        print(f"Removed the link {args.name} from project {args.id}")
    else:
        print(f"Removed repository {args.name} from project {args.id}")
    return 0


def cmd_artifacts_list(args: argparse.Namespace) -> int:
    rows = [
        (
            artifact.full_name,
            record.media_type,
            str(record.size),
            record.author,
            record.created_at[:19],
            artifact.title or "",
        )
        for artifact, record in artifacts.of_session(args.session, args.run)
    ]
    widths = [max((len(row[i]) for row in rows), default=0) for i in range(5)]
    for *aligned, title in rows:
        cells = [cell.ljust(width) for cell, width in zip(aligned, widths, strict=True)]
        print("  ".join([*cells, title]).rstrip())
    return 0


def cmd_artifacts_show(args: argparse.Namespace) -> int:
    artifact, record = artifacts.find(args.session, args.name)
    if not artifacts.is_text(record.media_type):
        raise artifacts.ArtifactError(
            f"{artifact.full_name} is binary ({record.media_type}): write it to a file with "
            f"lado artifacts get {args.session} {artifact.full_name} -o FILE"
        )
    sys.stdout.write(artifacts.content(record).decode(errors="replace"))
    return 0


def cmd_artifacts_get(args: argparse.Namespace) -> int:
    artifact, record = artifacts.find(args.session, args.name)
    if args.output:
        Path(args.output).write_bytes(artifacts.content(record))
        return 0
    if sys.stdout.isatty() and not artifacts.is_text(record.media_type):
        raise artifacts.ArtifactError(
            f"{artifact.full_name} is binary ({record.media_type}): give -o FILE"
        )
    sys.stdout.flush()
    sys.stdout.buffer.write(artifacts.content(record))
    sys.stdout.buffer.flush()
    return 0


def _kept(worktrees: dict[str, str], what: str) -> None:
    for tree, branch in worktrees.items():
        print(f"  {what} worktree {tree} (branch {branch})")
    if worktrees:
        print("Remove a worktree with: git worktree remove <path>")


def cmd_finish(args: argparse.Namespace) -> int:
    print(runtime.finish_worker(args.session, args.agent, args.discard).text())
    return 0


def cmd_server(args: argparse.Namespace) -> int:
    from lado.server import run as server_run  # FastAPI loads only for the server

    if args.action == "stop":
        info, needing = server_run.stop_by_hand(args.force)
        print(
            f"Stopped the LADO server at {info['url']}."
            if info
            else "The LADO server is not running."
        )
        if needing:
            print(
                f"lado: the running sessions {', '.join(needing)} start it again at their "
                "agents' next step (stop them with lado stop --all)",
                file=sys.stderr,
            )
        return 0
    if args.force:
        raise runtime.LadoError("--force goes with lado server stop")
    return server_run.serve(args.host, args.port, args.new_token, args.started_by)


def cmd_doctor(args: argparse.Namespace) -> int:
    from lado import doctor

    _sources_warning()
    return doctor.main()


def cmd_bug_report(args: argparse.Namespace) -> int:
    """`lado bug-report`: the warning, the report and its link, then, on a terminal where a
    browser can show, the question whether to open it. Sends nothing: only the human's `y`
    opens the link, and only GitHub's form, once they submit it, makes the issue."""
    import ipaddress
    import webbrowser

    from lado import bug_report, doctor
    from lado.server import run as server_run

    info = server_run.running()
    server = None
    if info is not None:
        host = info.get("host", "127.0.0.1")
        try:
            loopback = ipaddress.ip_address(host).is_loopback
        except ValueError:
            loopback = False
        server = doctor.ServerState(open_to_network=not loopback, up_seconds=None)
    report = bug_report.build(doctor.system_info(), server)
    print(bug_report.WARNING)
    print(report.text)
    print(f"Open a new issue: {report.url}")
    if not (sys.stdin.isatty() and sys.stdout.isatty() and bug_report.can_show_browser()):
        return 0
    print("Open it in the browser? [y/N] ", end="", flush=True)
    try:
        answer = sys.stdin.readline()
    except KeyboardInterrupt:
        print()
        return 0
    if not answer:  # EOF
        print()
        return 0
    if answer.strip().lower() not in ("y", "yes"):
        return 0
    try:
        opened = webbrowser.open(report.url)
    except Exception:  # webbrowser.Error, or a browser command that cannot run
        opened = False
    if not opened:
        print("could not open a browser: open the link above")
    return 0


def cmd_telemetry(args: argparse.Namespace) -> int:
    """`lado telemetry [status|on|off|show]`, and the detached sender, `send`."""
    if args.sub == "send":
        return telemetry.send()
    if args.sub in ("on", "off"):
        if os.environ.get("LADO_AGENT"):
            raise runtime.LadoError(telemetry.IN_AGENT)
        telemetry.choose(args.sub)
        print(telemetry.ON if args.sub == "on" else telemetry.OFF)
        now = telemetry.state()
        if args.sub == "on" and not now.on:  # off by the environment, or no endpoint
            print(telemetry.status_lines(now)[0])
        return 0
    if args.sub == "show":
        shown = telemetry.preview()
        print("the next daily report:")
        print(json.dumps(shown["report"], indent=2))
        print("errors waiting to be sent:" + ("" if shown["errors"] else " none"))
        for event in shown["errors"]:
            print(json.dumps(event, indent=2))
        return 0
    for line in telemetry.status_lines():
        print(line)
    return 0


def _positive_days(text: str) -> int:
    try:
        days = int(text)
    except ValueError:
        days = 0
    if days < 1:
        raise argparse.ArgumentTypeError(f"not a positive whole number of days: {text}")
    return days


def cmd_stats(args: argparse.Namespace) -> int:
    """`lado stats [--days N | --all]`: reads lado.db and the error journal, sends nothing."""
    from lado import stats

    for line in stats.lines(None if args.all else args.days or stats.DEFAULT_DAYS):
        print(line)
    return 0


_NO_VALUE = object()  # `--key` given without a value, as it must be


# What `lado model-server probe` does not take may be a key (`--key -abc`, whose value
# argparse leaves over, a prefix `--k -abc`, a key with a space): refused without it, where
# argparse would print it as an unrecognized argument.
_PROBE_TAKES_NO_MORE = (
    "lado model-server probe takes an address and --key, nothing more; a server's key is "
    "never given on the command line (ps and the shell's history keep it): run lado "
    "model-server probe <address> --key and type it, or pipe it in"
)
_ADD_TAKES_NO_MORE = (
    "lado model-server add takes a name, an address, --key and --replace, nothing more; a "
    "server's key is never given on the command line (ps and the shell's history keep it): "
    "run lado model-server add <name> <address> --key and type it, or pipe it in"
)
_GIT_ADD_TAKES_NO_MORE = (
    "lado git-server add takes an address, --token, --kind and --certificate, nothing more; a "
    "server's token is never given on the command line (ps and the shell's history keep it): "
    "run lado git-server add <address> --token and type it, or pipe it in"
)
_TAKES_NO_MORE = {
    "model-server probe": _PROBE_TAKES_NO_MORE,
    "model-server add": _ADD_TAKES_NO_MORE,
    "git-server add": _GIT_ADD_TAKES_NO_MORE,
}


class _ServerParser(argparse.ArgumentParser):
    """The parser of a `lado model-server` or `lado git-server` command: the errors of those
    that take a key or a token (an argument of -h or --help, a missing address) would name a
    word of argv, which may be the secret; the usage and a fixed text instead, exit 1."""

    def error(self, message: str):
        refusal = _TAKES_NO_MORE.get(" ".join(self.prog.split()[-2:]))
        if refusal is None:
            super().error(message)
        self.print_usage(sys.stderr)
        self.exit(1, f"lado: {refusal}\n")


def _server_key(args: argparse.Namespace, again: str) -> str | None:
    """The key of `--key`, None without it: asked without echo or read from stdin, never
    taken from argv, where `again` (the command run, with its address) is named to run with
    a bare --key."""
    if args.key is None:
        return None
    if args.key is not _NO_VALUE:
        raise runtime.LadoError(
            "a server's key is never given on the command line (ps and the shell's history "
            f"keep it); run {again} --key and type it, or pipe it in"
        )
    from lado import model_settings

    key = _read_secret("Key of the server (not shown): ")
    try:
        model_settings.check_key(key)  # empty, or stdin read past the limit: never cut
    except model_settings.Refused as exc:
        raise runtime.LadoError(str(exc)) from None
    return key


def _warn_line(line: str) -> None:
    print(f"lado: warning: {line}", file=sys.stderr)


def _refused(exc: Exception) -> int:
    """A probe's or an entry's refusal and its hint on stderr; exit 1."""
    for line in (str(exc), getattr(exc, "hint", "")):
        if line:
            print(f"lado: {line}", file=sys.stderr)
    return 1


def _table(header: list[str], rows: list[list[str]]) -> None:
    """`rows` under `header`, each column but the last padded to its widest cell."""
    widths = [max(len(row[i]) for row in [header, *rows]) for i in range(len(header) - 1)]
    for row in [header, *rows]:
        cells = [cell.ljust(width) for cell, width in zip(row[:-1], widths, strict=True)]
        print("  ".join([*cells, row[-1]]).rstrip())


def cmd_model_server_probe(args: argparse.Namespace) -> int:
    """`lado model-server probe <address> [--key]`: what the server is (lado.model_servers);
    exit 1 for no server it knows, 2 for an address it does not probe. The key is asked
    without echo or read from stdin, never taken from argv, and kept nowhere."""
    from lado import model_servers

    try:
        root, _ = model_servers.address(args.address)
    except ValueError as exc:
        print(f"lado: {exc}", file=sys.stderr)
        return 2
    key = _server_key(args, f"{model_servers.PROBE_COMMAND} {root}")
    warning = model_servers.plain_http_warning(root, key)
    if warning:
        _warn_line(warning)
    try:
        found = model_servers.probe(args.address, key)
    except model_servers.ProbeError as exc:
        return _refused(exc)
    for line in model_servers.lines(found):
        print(line)
    return 0


def cmd_model_server_add(args: argparse.Namespace) -> int:
    """`lado model-server add <name> <address> [--key] [--replace]`: probe the server and save
    it under the name, or replace a saved one's address and key (lado.model_settings); exit
    1 for a refusal, 2 for an address the probe does not take. The key as the probe's."""
    from lado import model_servers, model_settings

    try:
        root, _ = model_servers.address(args.address)
    except ValueError as exc:
        print(f"lado: {exc}", file=sys.stderr)
        return 2
    try:
        saved = model_settings.server_to_add(args.name, args.replace)
        key = _server_key(args, f"{model_settings.add_command(args.name, args.replace)} {root}")
        notes: list[str] = []
        found = model_settings.add_server(
            args.name, args.address, key, replace=args.replace, warn=_warn_line, note=notes.append
        )
    except (model_servers.ProbeError, model_settings.Refused) as exc:
        return _refused(exc)
    for line in [*model_servers.lines(found), *notes]:
        print(line)
    if saved is not None:
        print(f'Replaced model server "{saved.name}".')
    else:
        print(f'Saved model server "{args.name}".')
    return 0


def cmd_model_server_list(args: argparse.Namespace) -> int:
    """`lado model-server list`: the saved servers, asking none of them."""
    from lado import model_settings

    servers = state.model_servers()
    if not servers:
        print("No model servers. Add one: lado model-server add <name> <address> [--key]")
        return 0
    rows = [
        [
            server.name,
            server.address,
            server.kind,
            "yes" if model_settings.has_key(server) else "no",
            ", ".join(model_settings.clis(server)) or "none",
        ]
        for server in servers
    ]
    _table(["NAME", "ADDRESS", "TYPE", "KEY", "CLIs"], rows)
    return 0


def cmd_model_server_remove(args: argparse.Namespace) -> int:
    """`lado model-server remove <name> [--with-models]`: the server and its key file;
    refused while a model uses it, unless `--with-models` removes those models first."""
    from lado import model_settings

    try:
        name = model_settings.remove_server(
            args.name,
            with_models=args.with_models,
            removed=lambda model: print(f'Removed model "{model}".'),
            cleared=_print_cleared,
        )
    except model_settings.Refused as exc:
        return _refused(exc)
    print(f'Removed model server "{name}".')
    return 0


def _git_address(text: str):
    """The address of a git server, None after saying why it is not one (exit 2)."""
    from lado import git_servers

    try:
        return git_servers.address(text)
    except ValueError as exc:
        print(f"lado: not a git server's address: {exc}", file=sys.stderr)
        return None


def _certificate_file(given: str) -> str:
    """The PEM LADO keeps of the certificate file `given` (`-`: stdin), checked by
    lado.git_certificates.from_file; Refused naming the file."""
    from lado import git_certificates, git_servers

    try:
        if given == "-":
            data = sys.stdin.buffer.read(git_certificates.MAX_FILE + 1)
        else:
            with open(given, "rb") as file:
                data = file.read(git_certificates.MAX_FILE + 1)
    except OSError as exc:
        why = (exc.strerror or type(exc).__name__).lower()
        raise git_servers.Refused(f"cannot read {given}: {why}") from None
    try:
        return git_certificates.from_file(data, "stdin" if given == "-" else given)
    except git_certificates.BadFile as exc:
        raise git_servers.Refused(str(exc)) from None


def _offer_lines(offer, before) -> list[str]:
    """A certificate a check offers to trust, as `check` and `add` print it under their
    refusal: the saved one it replaces, who signed it, its validity, its fingerprint."""
    lines = []
    if before is not None:
        lines.append(f"  Before     {before.subject} · {before.sha256[:23]}…")
    signer = f"{offer.subject} · {offer.issuer}" if offer.issuer else offer.subject
    if offer.own:
        lines.append(f"  Certificate  {offer.subject} · signed by itself")
    elif offer.leaf:  # the server's own, signed by an authority it does not send
        by = offer.issuer or "another authority"
        lines.append(f"  Certificate  {offer.subject} · signed by {by}")
    else:
        lines.append(f"  Signed by  {signer}")
    lines.append(f"  Valid      {offer.not_before.date()} to {offer.not_after.date()}")
    lines.append(f"  SHA-256    {offer.sha256}")
    if offer.leaf:
        lines.append("  the server's own certificate, not an authority: it changes when renewed")
    elif offer.intermediate:
        lines.append("  the server does not send its root authority: the highest one it sent")
    return lines


def _failed(text: str, hint: str, offer=None, before=None) -> int:
    """A git server's refusal or a check's failure on stderr, with the certificate it offers
    between its line and its hint; exit 1."""
    print(f"lado: {text}", file=sys.stderr)
    if offer is not None:
        for line in _offer_lines(offer, before):
            print(line, file=sys.stderr)
    if hint:
        print(f"lado: {hint}", file=sys.stderr)
    return 1


def _refused_with_offer(exc) -> int:
    return _failed(str(exc), exc.hint, exc.offer, exc.before)


def cmd_git_server_add(args: argparse.Namespace) -> int:
    """`lado git-server add <address> --token [--kind K] [--certificate F]`: tell the
    server's kind by its API, trusting the certificate file F alone when given, and save it
    with its token (and F); exit 1 for a refusal, 2 for an address it does not take. The
    token is asked without echo or read from stdin, never taken from argv."""
    from lado import git_kinds, git_servers

    at = _git_address(args.address)
    if at is None:
        return 2
    if args.certificate == "-":  # stdin holds the token
        print(
            "lado: add reads the token from stdin: give the certificate as a file, or add the "
            "server first and give it with lado git-server certificate <address> -",
            file=sys.stderr,
        )
        return 2
    again = f"{git_servers.ADD} {at.root} --token"
    try:
        git_servers.check_kind(at, args.kind)
        if args.token is None:
            raise git_servers.Refused(
                f"a git server is added with its token: run {again} and type it, or pipe it in"
            )
        if args.token is not _NO_VALUE:
            raise git_servers.Refused(
                "a server's token is never given on the command line (ps and the shell's "
                f"history keep it); run {again} and type it, or pipe it in"
            )
        certificate = _certificate_file(args.certificate) if args.certificate else None
        saved, replaced, checked = git_servers.add(
            at,
            lambda: _read_secret("Token of the server (not shown): "),
            args.kind,
            _warn_line,
            certificate,
        )
    except git_servers.Refused as exc:
        return _refused_with_offer(exc)
    kind = git_kinds.by_name(saved.kind)
    if checked.unchecked:
        _warn_line(
            f"{saved.address} could not be checked ({checked.unchecked}); saved as "
            f"{kind.title if kind else saved.kind}"
        )
    if line := checked.line():
        print(line)
    print(f"{'Replaced' if replaced else 'Saved'} git server {saved.address}.")
    if lacks := checked.lacks():
        _warn_line(lacks)
        print(f"lado: {checked.replace_hint(at)}", file=sys.stderr)
    print(git_servers.RESTART)
    return 0


def cmd_git_server_list(args: argparse.Namespace) -> int:
    """`lado git-server list`: the saved servers, asking none of them."""
    from lado import commit_authors, git_kinds, git_servers

    lado = commit_authors.lado()
    print(f"LADO's commit author: {commit_authors.text(lado) if lado else '-'}")
    servers = state.git_servers()
    if not servers:
        print(f"No git servers. Add one: {git_servers.ADD} <address> --token")
        return 0
    rows = []
    for server in servers:
        kind = git_kinds.by_name(server.kind)
        rows.append(
            [
                server.address,
                kind.title if kind else server.kind,
                server.login or "not checked",
                "yes" if git_servers.has_token(server) else "no",
                _certificate_cell(server),
                git_servers.author_text(server) or "-",
            ]
        )
    _table(["ADDRESS", "KIND", "LOGIN", "TOKEN", "CERTIFICATE", "AUTHOR"], rows)
    return 0


def _certificate_cell(server) -> str:
    from lado import git_servers

    found = git_servers.certificate_info(server)
    if found is None:
        return "-"
    return f"{'expired' if found.expired else 'until'} {found.not_after.date()}"


def cmd_git_server_certificate(args: argparse.Namespace) -> int:
    """`lado git-server certificate <address> [<file>|-|--clear]`: trust the certificate
    file for the saved server of the address's host, then check it; clear it; or show it.
    Exit 1 for a refusal, 2 for an address it does not take or a file with --clear."""
    from lado import git_servers

    at = _git_address(args.address)
    if at is None:
        return 2
    if args.clear and args.file is not None:
        print("lado: --clear takes no file", file=sys.stderr)
        return 2
    try:
        if args.clear:
            git_servers.clear_certificate(at)
            print(f"{at.root} is trusted by this computer's authorities again.")
            print(git_servers.RESTART)
            return 0
        if args.file is None:
            found = git_servers.certificate_info(git_servers.saved_server(at))
            if found is None:
                print(f"No certificate: LADO trusts this computer's authorities for {at.root}.")
            else:
                ends = "expired on" if found.expired else "valid until"
                print(f"{found.subject}, {ends} {found.not_after.date()}")
            return 0
        git_servers.saved_server(at)  # no file is read for an address of no server
        pem = _certificate_file(args.file)
        server = git_servers.set_certificate(at, pem)
    except git_servers.Refused as exc:
        return _refused(exc)
    print(f"Trusted {git_servers.certificate_info(server).subject} for {server.address}.")
    try:
        checked = git_servers.check(at)
    except git_servers.Refused as exc:
        _refused_with_offer(exc)
    else:
        if checked.outcome == "ok":
            print(checked.text)
        else:
            _failed(checked.text, checked.hint, checked.offer, checked.before)
    print(git_servers.RESTART)
    return 0


def _half_author(args: argparse.Namespace) -> bool:
    """Whether `--name`, `--email` and `--clear` do not go together, said on stderr: the
    command exits 2."""
    given = args.name is not None or args.email is not None
    if args.clear and given:
        print("lado: --clear takes no --name or --email", file=sys.stderr)
        return True
    if given and (args.name is None or args.email is None):
        print("lado: --name and --email go together", file=sys.stderr)
        return True
    return False


def _lado_author_line() -> str:
    """What agents commit as outside a project and a git server (lado.commit_authors)."""
    from lado import commit_authors

    found = commit_authors.lado()
    if found is not None:
        return commit_authors.text(found)
    try:
        own = commit_authors.git_own("/")
    except commit_authors.Unreadable as exc:
        raise runtime.LadoError(f"git cannot read its config: {exc}") from None
    if own is not None:
        return commit_authors.LADO_GIT.format(author=commit_authors.text(own))
    return commit_authors.LADO_NOBODY


def _unsigned(paths: list[str], project_id: str | None = None) -> list[str]:
    """lado.commit_authors.unsigned, a git that cannot read its config said as LadoError."""
    from lado import commit_authors

    try:
        return commit_authors.unsigned(paths, project_id)
    except commit_authors.Unreadable as exc:
        raise runtime.LadoError(f"git cannot read its config: {exc}") from None


def _restart(nobody: bool) -> str:
    """The last line of a change: the restart promise, or with nobody left to sign the
    commits that running agents keep their author."""
    from lado import commit_authors, git_servers

    return commit_authors.RUNNING_KEEP if nobody else git_servers.AUTHOR_RESTART


def _lado_author(args: argparse.Namespace) -> int:
    """`lado git-server author [--name N --email E | --clear]`: LADO's own commit author;
    a change is the human's alone, as it reaches every repository."""
    from lado import commit_authors, git_servers

    if args.clear or args.name is not None:
        _human_only("git-server author")
    try:
        if args.clear:
            commit_authors.clear_lado()
            print(commit_authors.LADO_CLEARED, flush=True)  # done, whatever git says next
            lines = [_lado_author_line()]
        elif args.name is not None:
            author = commit_authors.set_lado(args.name, args.email)
            lines = [commit_authors.LADO_SET.format(author=commit_authors.text(author))]
        else:
            lines = [_lado_author_line()]
    except git_servers.Refused as exc:
        return _refused(exc)
    if args.clear or args.name is not None:
        lines.append(_restart(lines == [commit_authors.LADO_NOBODY]))
    print("\n".join(lines))
    return 0


def cmd_git_server_author(args: argparse.Namespace) -> int:
    """`lado git-server author [<address>] [--name N --email E | --clear]`: set, clear or
    show the commit author of the server of the address's host (lado.git_servers), or
    without an address LADO's own (lado.commit_authors); exit 1 for a refusal, 2 for an
    address it does not take or a half author."""
    from lado import commit_authors, git_servers

    if _half_author(args):
        return 2
    if args.address is None:
        return _lado_author(args)
    at = _git_address(args.address)
    if at is None:
        return 2
    given = args.name is not None
    nobody = False
    try:
        if given:
            server = git_servers.set_author(at, args.name, args.email)
            author = git_servers.author_text(server)
            lines = [git_servers.AUTHOR_SET.format(address=server.address, author=author)]
        else:
            server = git_servers.clear_author(at) if args.clear else git_servers.saved_server(at)
            author = None if args.clear else git_servers.author_text(server)
            # Outside any repository: the server's own are not known to LADO.
            nobody = author is None and bool(_unsigned(["/"]))
            if author is not None:
                lines = [author]
            elif nobody:
                text = (
                    git_servers.AUTHOR_CLEARED_NOBODY if args.clear else git_servers.AUTHOR_NOBODY
                )
                lines = [text.format(address=server.address), commit_authors.SET_HINT]
            else:
                text = git_servers.AUTHOR_CLEARED if args.clear else git_servers.AUTHOR_NONE
                lines = [text.format(address=server.address)]
    except git_servers.Refused as exc:
        return _refused(exc)
    if args.clear or given:
        lines.append(_restart(nobody))
    print("\n".join(lines))
    return 0


def cmd_git_server_check(args: argparse.Namespace) -> int:
    """`lado git-server check <address>`: ask the saved server again with its token
    (lado.git_servers.check); exit 0 when it works, 1 for any other outcome, 2 for an
    address it does not take."""
    from lado import git_servers

    at = _git_address(args.address)
    if at is None:
        return 2
    try:
        found = git_servers.check(at)
    except git_servers.Refused as exc:
        return _refused(exc)
    if found.outcome == "ok":
        print(found.text)
        return 0
    return _failed(found.text, found.hint, found.offer, found.before)


def cmd_git_server_remove(args: argparse.Namespace) -> int:
    """`lado git-server remove <address>`: the server of the address's host and its token."""
    from lado import git_servers

    at = _git_address(args.address)
    if at is None:
        return 2
    try:
        removed, warning = git_servers.remove(at)
    except git_servers.Refused as exc:
        return _refused(exc)
    print(f"Removed git server {removed.address}.")
    if warning:
        _warn_line(warning)
    return 0


def _print_cleared(cli: str) -> None:
    from lado import model_settings

    print(f"{model_settings.cli_title(cli)}'s default model is cleared.")


def cmd_model_add(args: argparse.Namespace) -> int:
    """`lado model add <name> --cli <cli> --model <model> --server <server>`: check the model
    against its server's list and save it under the name (lado.model_settings)."""
    from lado import model_check, model_settings

    try:
        saved, verdict = model_settings.add_model(args.name, args.cli, args.model, args.server)
    except model_settings.Refused as exc:
        return _refused(exc)
    if verdict.kind == model_check.WARN:
        _warn_line(verdict.text)
    server = state.model_server(args.server)
    on = f" on {server.name}" if server else ""
    title = providers.get(saved.cli).title
    print(f'Saved model "{saved.name}": {title}, {saved.model}{on} ({verdict.text})')
    return 0


def _print_defaults(clis: list[str]) -> None:
    """The default models of `clis`, running no CLI and asking no server."""
    from lado import model_settings

    shown = {default.ref.cli: default for default in model_settings.defaults()}
    rows = []
    for cli in clis:
        default = shown.get(cli)
        name = default.name if default else "—"
        server = default.server if default and default.server else "—"
        rows.append([model_settings.cli_title(cli), name, server])
    _table(["CLI", "DEFAULT MODEL", "SERVER"], rows)


def cmd_model_default(args: argparse.Namespace) -> int:
    """`lado model default [<cli> [<model> | --clear]]`: print the agent CLIs' default models,
    set one or clear it (lado.model_settings)."""
    from lado import model_check, model_settings

    if args.clear and (args.cli is None or args.model is not None):
        args.default_parser.error("--clear takes an agent CLI and no model")
    if args.cli is None:
        _print_defaults(list(providers.names()))
        return 0
    try:
        if args.clear:
            title = model_settings.cli_title(args.cli)
            cleared = model_settings.clear_default(args.cli)
            print(
                f"{title}'s default model is cleared."
                if cleared
                else f"{title} has no default model."
            )
            return 0
        if args.model is None:
            model_settings.known_cli(args.cli)
            _print_defaults([args.cli])
            return 0
        ref, verdict = model_settings.set_default(
            args.cli,
            args.model,
            lambda provider: runtime.agents_env(runtime.agent_layers(None), provider),
        )
    except model_settings.Refused as exc:
        return _refused(exc)
    title = model_settings.cli_title(ref.cli)
    if verdict is None:
        saved = state.model_by_id(ref.model_id or "")
        servers = {server.id: server.name for server in state.model_servers()}
        if saved is not None:
            on = servers.get(saved.server, saved.server)
            print(f"{title}'s default model: {saved.name} ({saved.model} on {on})")
        return 0
    if verdict.kind == model_check.WARN:
        _warn_line(verdict.text)
    print(f"{title}'s default model: {ref.builtin} ({verdict.text})")
    return 0


def cmd_model_list(args: argparse.Namespace) -> int:
    """`lado model list`: the configured models, running no CLI and asking no server."""
    models = state.models()
    if not models:
        print(
            "No models. Add one: lado model add <name> --cli <cli> --model <model> "
            "--server <server>"
        )
        return 0
    servers = {server.id: server.name for server in state.model_servers()}
    known = providers.names()
    rows = [
        [
            model.name,
            providers.get(model.cli).title if model.cli in known else model.cli,
            model.model,
            servers.get(model.server, model.server),
        ]
        for model in models
    ]
    _table(["NAME", "CLI", "MODEL", "SERVER"], rows)
    return 0


def cmd_model_remove(args: argparse.Namespace) -> int:
    """`lado model remove <name>…`: the models, all found before any is removed; their
    servers stay."""
    from lado import model_settings

    try:
        model_settings.remove_models(
            args.names, lambda name: print(f'Removed model "{name}".'), _print_cleared
        )
    except model_settings.Refused as exc:
        return _refused(exc)
    return 0


def _ui_restart(args: argparse.Namespace, info: dict, container: bool) -> dict:
    """The server `lado ui` opens when one runs (its server.json `info`): that one, or one
    restarted on the address `--host`/`--port` ask for (each kept from the running one when
    not given) or for this LADO's version (an old server would serve this LADO's bundle from
    disk against its own, older API), saying so on stderr. In a container another address is
    refused: its .env sets it."""
    from lado.server import run as server_run

    old = (info["host"], info["port"])
    host = server_run.address(args.host) if args.host is not None else old[0]
    want = (host, args.port or old[1])
    if container and host != old[0]:
        raise runtime.LadoError(
            f"the LADO server already runs at {info['url']}, listening on {info['host']}, "
            f"not on {args.host}; in a container its address is set by the container's .env"
        )
    if container and want[1] != old[1]:
        raise runtime.LadoError(
            f"the LADO server already runs at {info['url']}, not on port {args.port}; "
            "in a container its address is set by the container's .env"
        )
    version = info["version"]
    if want == old and version == lado.__version__:
        return info
    try:
        info = server_run.restart(want)
    except server_run.NotStopped as error:
        what = (
            f"is version {version}, this LADO is {lado.__version__}"
            if want == old
            else f"listens on {old[0]}:{old[1]}, not on {want[0]}:{want[1]}"
        )
        raise runtime.LadoError(
            f"the running LADO server {what}, and stopping it failed: {error}; "
            "stop it with `lado server stop --force`, then run `lado ui` again"
        ) from error
    if version != info["version"]:
        print(f"lado: restarted the LADO server: {version} -> {info['version']}", file=sys.stderr)
    if want != old:
        print(
            f"lado: restarted the LADO server on {want[0]}:{want[1]} (it ran on {old[0]}:{old[1]})",
            file=sys.stderr,
        )
    return info


def cmd_ui(args: argparse.Namespace) -> int:
    import webbrowser

    from lado import update
    from lado.server import app, auth
    from lado.server import run as server_run

    telemetry.ask_if_needed()

    container = update.in_container()
    info = server_run.running()
    if info is None:
        info = server_run.wait_ready(server_run.start_background(args.host, args.port))
    else:
        info = _ui_restart(args, info, container)
    if app.bundle_missing(app.STATIC):
        print(f"lado: warning: the web UI's bundle is missing: {app.BUILD_HINT}", file=sys.stderr)
    listening = server_run.Listening.of(info["host"], info["port"], container)
    if listening.warning:
        print(f"lado: warning: {listening.warning}", file=sys.stderr)
    if listening.note:
        print(f"lado: note: {listening.note}", file=sys.stderr)
    token = auth.token()
    url = f"{info['url']}/?token={token}"
    if args.no_open or container:  # a container has no browser: the host's opens the link
        print(url)
        if not args.no_open:
            print(OPEN_ON_HOST)
    else:
        print(f"Opening {url}")
        webbrowser.open(url)
    # The server's environment decides the link (LADO_PUBLIC_HOST), not this shell's.
    found = server_run.access(info["url"], token)
    link = found.get("link") if found else None
    if link:
        # In a container with --no-open stdout is the one local link a launcher reads.
        print(
            f"From another machine: {link}",
            file=sys.stderr if args.no_open and container else sys.stdout,
        )
    return 0


def _port(value: str) -> int:
    n = int(value)
    if not 0 <= n <= 65535:
        raise argparse.ArgumentTypeError("a port is 0 to 65535")
    return n


def _attach(name: str) -> int:
    if not tmux.has_session(name):
        print(f'No running session "{name}" (see lado ls)', file=sys.stderr)
        return 1
    env = {k: v for k, v in os.environ.items() if k != "TMUX"}  # allow attaching from tmux
    argv = tmux.attach_argv(name)
    os.execvpe(argv[0], argv, env)


def _count(value: str) -> int:
    n = int(value)
    if n < 0:
        raise argparse.ArgumentTypeError("N must be 0 or more")
    return n


def _without_arg(parser: argparse.ArgumentParser, default: list[str] | None = None) -> None:
    parser.add_argument(
        "--without",
        action="append",
        default=default,
        metavar="KIND:NAME[@KIT]",
        help=(
            "switch off agent:<name>, skill:<name>, mcp:<name> or flow:<name> in the session, "
            "or with @<kit> in that kit only, before the kits are combined; repeatable"
        ),
    )


class _Version(argparse.Action):
    """`--version`, as argparse's own, but with the version read only when asked for."""

    def __init__(self, option_strings: list[str], dest: str = argparse.SUPPRESS) -> None:
        super().__init__(
            option_strings,
            dest=dest,
            default=argparse.SUPPRESS,
            nargs=0,
            help="show program's version number and exit",
        )

    def __call__(self, parser, namespace, values, option_string=None) -> None:
        print(f"lado {lado.__version__}")
        parser.exit()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="lado",
        description="Layered Agent Delegation & Orchestration.",
        # Python 3.10 matches prefixes of --help and --version against every word, a
        # command's too: `--=<secret>` after `project set` was ambiguous and quoted.
        allow_abbrev=False,
    )
    parser.add_argument("--version", action=_Version)
    commands = parser.add_subparsers(dest="command", metavar="<command>")

    commands.add_parser(
        "doctor", help="check that tmux and the agent CLIs are installed"
    ).set_defaults(func=cmd_doctor)

    start = commands.add_parser(
        "start",
        help="start a supervisor agent for a git repository, or for a clone of a git URL",
    )
    start.add_argument(
        "path",
        nargs="?",
        help="repository (default: current dir), or a git URL to clone (https://, ssh://, "
        "git://, file:// or user@host:path)",
    )
    start.add_argument(
        "folder",
        nargs="?",
        help="with a git URL: the folder to clone into (default: <workspace>/<repo>, the "
        f"workspace being ${projects.WORKSPACE_VAR} or {projects.DEFAULT_WORKSPACE}); it must "
        "be new or empty",
    )
    start.add_argument(
        "--branch", help="with a git URL: the branch to clone (default: the remote's default)"
    )
    start.add_argument(
        "--new",
        action="store_true",
        help="make the folder, new or empty, a git repository with an empty first commit, "
        "then start there",
    )
    start.add_argument(
        "--project",
        metavar="ID",
        help="start in a repository of this project (lado project show ID lists them); "
        "needs --repo, and takes no folder",
    )
    start.add_argument(
        "--repo",
        metavar="NAME",
        help="with --project: the project's repository, a git folder in its folder",
    )
    start.add_argument(
        "--name",
        help=(
            "session name (default: repository folder name; in a project <project>-<repo>, "
            "said once when one repeats the other)"
        ),
    )
    start.add_argument(
        "--provider",
        help=f"agent CLI for the session's agents: {', '.join(providers.names())}; without "
        "it, a new session takes its folder's last session's provider if installed, else your "
        "last session's if installed, else the only one installed (a resume keeps its own)",
    )
    start.add_argument(
        "--permission-mode",
        help="permission mode for all agents, one their provider supports: "
        + "; ".join(
            f"{name}: {', '.join(providers.get(name).permission_modes)}"
            for name in providers.names()
        ),
    )
    start.add_argument(
        "--model",
        help="the model the session's agents of its provider's CLI start on: a name of the "
        "CLI's own or of a model saved for it (lado model list), checked before the start; '' "
        "is the CLI's own settings, past its default model; without it, a resume keeps the "
        "session's, and a session with none starts on the default model",
    )
    start.add_argument(
        "--kit",
        action="append",
        help=f"kit to take agents, skills and MCP servers from; repeat to combine kits "
        f"(default: {kits.DEFAULT_KIT}; a resumed session keeps its kits)",
    )
    _without_arg(start)  # a resumed session keeps its own unless given
    first = start.add_mutually_exclusive_group()
    first.add_argument(
        "--prompt",
        metavar="TEXT",
        help="a first message to the supervisor, from you, also on a resume; it answers in "
        "the UI's chat",
    )
    first.add_argument(
        "--prompt-file",
        metavar="FILE",
        help="the first message from a file; - reads it from stdin",
    )
    start.add_argument("--no-attach", action="store_true", help="do not attach to the session")
    # LADO's own resume (lado update): the supervisor waits for its CLI's login, where a
    # resume by hand is refused. Not for the human, so not listed.
    start.add_argument("--wait-for-login", action="store_true", help=argparse.SUPPRESS)
    start.set_defaults(func=cmd_start, start_parser=start)

    kits_cmd = commands.add_parser(
        "kits", help="list, show and check kits; add, update and remove installed ones"
    )
    kits_cmd.set_defaults(func=cmd_kits)
    kits_sub = kits_cmd.add_subparsers(dest="sub", metavar="<command>")
    show = kits_sub.add_parser("show", help="what kits combine into: agents, skills, MCP")
    show.add_argument("names", nargs="+", metavar="name")
    _without_arg(show, [])
    show.set_defaults(func=cmd_kits_show)
    check = kits_sub.add_parser("check", help="validate a kit and fetch its skill packs")
    check.add_argument("kit", help="kit folder or name")
    check.add_argument(
        "--tag",
        metavar="vX.Y.Z",
        help="check it as `lado kits add <address>@<tag>` would: the version tag, kit.yaml at "
        "the root saying that version (for a kit's CI)",
    )
    check.set_defaults(func=cmd_kits_check)
    add = kits_sub.add_parser("add", help="install a kit from git, a marketplace or a folder")
    add.add_argument(
        "spec",
        metavar="<git-url[@vX.Y.Z]|folder|kit[@vX.Y.Z]>",
        help="a git URL (cloned into the cache at the version tag, by default the latest "
        "release), a folder (linked, read in place), or with -m a kit's name in a marketplace; "
        "the kit's kit.yaml at the root",
    )
    add.add_argument("-m", "--marketplace", help="the marketplace that lists the kit")
    add.add_argument("--pre", action="store_true", help="the latest version may be a pre-release")
    add.add_argument(
        "--yes", action="store_true", help="install without asking (not from official)"
    )
    add.set_defaults(func=cmd_kits_add)
    update = kits_sub.add_parser(
        "update", help="move a kit installed from git to its latest or another version"
    )
    update.add_argument("name")
    update.add_argument("tag", nargs="?", metavar="vX.Y.Z", help="default: the latest release")
    update.add_argument(
        "--pre", action="store_true", help="the latest version may be a pre-release"
    )
    update.set_defaults(func=cmd_kits_update)
    outdated = kits_sub.add_parser(
        "outdated", help="installed kits against the versions their repositories have now"
    )
    outdated.set_defaults(func=cmd_kits_outdated)
    remove = kits_sub.add_parser("remove", help="remove an installed kit (its folder stays)")
    remove.add_argument("name")
    remove.set_defaults(func=cmd_kits_remove)

    markets = commands.add_parser(
        "marketplaces", help="list, add, remove, enable, disable and update kit marketplaces"
    )
    markets.set_defaults(func=cmd_marketplaces)
    markets_sub = markets.add_subparsers(dest="sub", metavar="<command>")
    markets_sub.add_parser("list", help="the marketplaces").set_defaults(func=cmd_marketplaces)
    market_add = markets_sub.add_parser("add", help="add a marketplace: a git repository")
    market_add.add_argument("name")
    market_add.add_argument("url", metavar="git-url")
    market_add.set_defaults(func=cmd_marketplaces_add)
    market_remove = markets_sub.add_parser("remove", help="remove a marketplace (not official)")
    market_remove.add_argument("name")
    market_remove.set_defaults(func=cmd_marketplaces_remove)
    for verb, enable in (("enable", True), ("disable", False)):
        toggle = markets_sub.add_parser(verb, help=f"{verb} a marketplace")
        toggle.add_argument("name")
        toggle.set_defaults(func=cmd_marketplaces_enable, enable=enable)
    market_update = markets_sub.add_parser(
        "update", help="fetch the latest list of a marketplace, or of each enabled one"
    )
    market_update.add_argument("name", nargs="?")
    market_update.set_defaults(func=cmd_marketplaces_update)
    # Gone: says how to move to `lado kits add`.
    sources_cmd = commands.add_parser("sources", help="gone: see lado kits add")
    sources_cmd.add_argument("rest", nargs=argparse.REMAINDER)
    sources_cmd.set_defaults(func=cmd_sources)

    commands.add_parser("ls", help="list sessions and agents").set_defaults(func=cmd_ls)

    log_cmd = commands.add_parser("log", help="show a session's messages and agent events")
    log_cmd.add_argument("session")
    log_cmd.add_argument("--agent", help="only lines where this agent sends, gets or acts")
    log_cmd.add_argument("-n", type=_count, metavar="N", help="show only the last N entries")
    log_cmd.add_argument(
        "-f", "--follow", action="store_true", help="keep printing new entries until Ctrl-C"
    )
    log_cmd.set_defaults(func=cmd_log)

    attach = commands.add_parser("attach", help="attach to a session's tmux windows")
    attach.add_argument("name", nargs="?")
    attach.set_defaults(func=cmd_attach)

    stop = commands.add_parser(
        "stop", help="stop a session and all its agents; lado start resumes it"
    )
    stop.add_argument("name", nargs="?")
    stop.add_argument(
        "--all", action="store_true", help="stop every session that is not stopped yet"
    )
    stop.set_defaults(func=cmd_stop)

    forget = commands.add_parser(
        "forget", help="delete a stopped session with its history, runs and gates"
    )
    forget.add_argument("session")
    forget.add_argument("--force", action="store_true", help="also if it has open runs")
    forget.set_defaults(func=cmd_forget)

    title = commands.add_parser(
        "title", help="print, set or clear a session's title, a label shown over its name"
    )
    title.add_argument("session")
    title_change = title.add_mutually_exclusive_group()
    title_change.add_argument(
        "text",
        nargs="?",
        help=f"the new title: one line, at most {runtime.MAX_TITLE} characters; the session's "
        "name stays as it is",
    )
    title_change.add_argument("--clear", action="store_true", help="remove the title")
    title.set_defaults(func=cmd_title)

    project = commands.add_parser(
        "project", help="the human's projects: folders in the workspace's projects/"
    )
    project.set_defaults(func=lambda _: project.print_help() or 0)
    project_sub = project.add_subparsers(dest="sub", metavar="<command>", parser_class=_QuietParser)
    project_sub.add_parser("list", help="every project with its folder").set_defaults(
        func=cmd_project
    )
    project_create = project_sub.add_parser(
        "create", help="make a project and its folder <workspace>/projects/<id>"
    )
    project_create.add_argument(
        "id", help="lowercase Latin letters, digits and -, at most 40; never changes"
    )
    project_create.add_argument("--title", help="what the human reads (default: the id)")
    project_create.set_defaults(func=cmd_project)
    project_show = project_sub.add_parser(
        "show",
        help="a project: its folder, when made, its repositories, variables and secrets' names",
    )
    project_show.add_argument("id")
    project_show.set_defaults(func=cmd_project)
    project_rename = project_sub.add_parser(
        "rename", help="change a project's title; its id and folder stay"
    )
    project_rename.add_argument("id")
    project_rename.add_argument("title", help='the new title; "" clears it')
    project_rename.set_defaults(func=cmd_project)
    project_delete = project_sub.add_parser(
        "delete", help="remove a project and its folder, after showing its unpushed work"
    )
    project_delete.add_argument("id")
    project_delete.add_argument(
        "--yes", action="store_true", help="remove it; without, only show what would go"
    )
    project_delete.set_defaults(func=cmd_project)
    project_set = project_sub.add_parser(
        "set",
        help="set a plain variable or a secret that the agents of the project's sessions get; "
        "they get it from their next start",
        refusal=_PROJECT_SET_TAKES_NO_MORE,
    )
    project_set.add_argument("id")
    project_set.add_argument("name", help="the variable's name, e.g. BOARD_URL")
    project_set.add_argument(
        "value", nargs="?", help="its value; one starting with - goes after --; none for a secret"
    )
    project_set.add_argument(
        "--secret",
        action="store_true",
        help="a secret: asked without echo, or read from stdin; never shown again",
    )
    project_set.set_defaults(func=cmd_project, quiet_parser=project_set)
    project_author = project_sub.add_parser(
        "author",
        help="the name and email the agents of a project commit with, in every repository",
        description="Without options: show the project's commit author.",
    )
    project_author.add_argument("id")
    project_author.add_argument("--name", help="the author's name, with --email")
    project_author.add_argument("--email", help="the author's email, with --name")
    project_author.add_argument(
        "--clear", action="store_true", help="agents commit as LADO's or a git server's author"
    )
    project_author.set_defaults(func=cmd_project_author)
    project_unset = project_sub.add_parser("unset", help="remove a project's variable or secret")
    project_unset.add_argument("id")
    project_unset.add_argument("name")
    project_unset.set_defaults(func=cmd_project)
    project_repo = project_sub.add_parser(
        "repo", help="add a repository to a project (a clone or from scratch) or remove one"
    )
    project_repo.set_defaults(func=lambda _: project_repo.print_help() or 0)
    repo_sub = project_repo.add_subparsers(dest="repo_sub", metavar="<command>")
    repo_add = repo_sub.add_parser(
        "add", help="clone a git URL, or make a repository from scratch, in the project's folder"
    )
    repo_add.add_argument("id")
    repo_add.add_argument("url", nargs="?", help="the git URL to clone")
    repo_add.add_argument(
        "--new", metavar="NAME", help="make NAME a repository with an empty first commit instead"
    )
    repo_add.add_argument(
        "--name",
        help="the repository's folder name (default: the URL's); Latin letters, digits, ., _ "
        "and -, at most 100",
    )
    repo_add.add_argument("--branch", help="the branch to clone (default: the remote's)")
    repo_add.set_defaults(func=cmd_project_repo, repo_parser=repo_add)
    repo_remove = repo_sub.add_parser(
        "remove",
        help="remove a repository and forget its sessions, after showing its unpushed work",
    )
    repo_remove.add_argument("id")
    repo_remove.add_argument("name")
    repo_remove.add_argument(
        "--yes", action="store_true", help="remove it; without, only show what would go"
    )
    repo_remove.set_defaults(func=cmd_project_repo)

    artifacts_cmd = commands.add_parser(
        "artifacts", help="list a session's artifacts, show or get one (also when stopped)"
    )
    artifacts_cmd.set_defaults(func=lambda _: artifacts_cmd.print_help() or 0)
    artifacts_sub = artifacts_cmd.add_subparsers(dest="sub", metavar="<command>")
    artifacts_list = artifacts_sub.add_parser("list", help="the session's artifacts")
    artifacts_list.add_argument("session")
    artifacts_list.add_argument("--run", help="only this run's artifacts")
    artifacts_list.set_defaults(func=cmd_artifacts_list)
    full_name = "<run>/<name> in a run's scope, <name> in the session's"
    artifacts_show = artifacts_sub.add_parser("show", help="print a text artifact")
    artifacts_show.add_argument("session")
    artifacts_show.add_argument("name", metavar="full-name", help=full_name)
    artifacts_show.set_defaults(func=cmd_artifacts_show)
    artifacts_get = artifacts_sub.add_parser("get", help="write an artifact's bytes")
    artifacts_get.add_argument("session")
    artifacts_get.add_argument("name", metavar="full-name", help=full_name)
    artifacts_get.add_argument("-o", dest="output", metavar="FILE", help="default: stdout")
    artifacts_get.set_defaults(func=cmd_artifacts_get)

    finish = commands.add_parser(
        "finish", help="end a worker whose branch is merged: its window, worktree and branch"
    )
    finish.add_argument("session")
    finish.add_argument("agent")
    finish.add_argument(
        "--discard",
        action="store_true",
        help="also end it if its work is not merged or not committed, and throw that work away",
    )
    finish.set_defaults(func=cmd_finish)

    flow_set = commands.add_parser(
        "flow-set", help="put a flow run into a state, e.g. past a gate or a loop limit"
    )
    flow_set.add_argument("session")
    flow_set.add_argument("run", help="the run's name, <flow>/<name> (see lado ls)")
    flow_set.add_argument("state", help="a state of the run's flow")
    flow_set.add_argument("--reason", required=True, help="why; the next step is told")
    flow_set.set_defaults(func=cmd_flow_set)

    answer = commands.add_parser(
        "answer",
        help="answer a flow run that waits for the human; asks when options are left out",
    )
    answer.add_argument("session", nargs="?", help="default: open gates of all sessions")
    answer.add_argument("gate", nargs="?", help="the gate's number, or its run's name")
    answer.add_argument("option", nargs="?", help="e.g. approve, reject, continue, cancel")
    answer.add_argument("-m", dest="comment", metavar="COMMENT", help="for the next step")
    answer.set_defaults(func=cmd_answer)

    port_help = "exactly this port; 0 for any free one (default: 8000 or the next free to 8020)"
    server = commands.add_parser(
        "server", help="run the UI server of this LADO_HOME in the foreground; stop: end it"
    )
    server.add_argument("action", nargs="?", choices=["stop"], help="stop the running server")
    server.add_argument(
        "--force",
        action="store_true",
        help="with stop: stop it also while sessions started in server mode need it",
    )
    server.add_argument("--port", type=_port, help=port_help)
    host_help = (
        "address to listen on (default 127.0.0.1); 0.0.0.0 or another non-loopback address "
        "opens the UI to other machines, unencrypted"
    )
    server.add_argument("--host", default="127.0.0.1", help=host_help)
    server.add_argument(
        "--new-token", action="store_true", help="make a new token; links with the old one stop"
    )
    # Who started it in the background (lado.server_start): LADO's own, not the human's.
    server.add_argument("--started-by", help=argparse.SUPPRESS)
    server.set_defaults(func=cmd_server)

    ui = commands.add_parser(
        "ui", help="open the web UI; starts the UI server in the background if none runs"
    )
    ui.add_argument("--no-open", action="store_true", help="only print the link")
    ui.add_argument("--port", type=_port, help=f"for a server it starts: {port_help}")
    ui.add_argument("--host", help=f"for a server it starts: {host_help}")
    ui.set_defaults(func=cmd_ui)

    update_cmd = commands.add_parser(
        "update",
        help="upgrade LADO (uv tool or pipx) and restart the running sessions and UI server",
    )
    update_cmd.add_argument(
        "version", nargs="?", metavar="X.Y.Z", help="this version (default: the latest)"
    )
    update_cmd.add_argument("--yes", action="store_true", help="update without asking")
    # The UI server's: the update it started writes this id into its result, and only to
    # update.log, since nobody reads its terminal.
    update_cmd.add_argument("--id", help=argparse.SUPPRESS)
    update_cmd.set_defaults(func=cmd_update)

    uninstall_cmd = commands.add_parser(
        "uninstall",
        help="remove LADO: stop its sessions and UI server, clean their repositories, "
        "delete LADO_HOME and the program",
    )
    uninstall_cmd.add_argument(
        "--dry-run", action="store_true", help="print what it would do, change nothing"
    )
    uninstall_cmd.add_argument(
        "--keep-data",
        action="store_true",
        help="stop everything and remove the program, but keep LADO_HOME and the repositories",
    )
    uninstall_cmd.add_argument("--yes", action="store_true", help="uninstall without asking")
    uninstall_cmd.set_defaults(func=cmd_uninstall)

    telemetry_cmd = commands.add_parser(
        "telemetry",
        help="anonymous usage statistics and LADO's errors for its maintainers: status, on, "
        "off, show",
    )
    telemetry_cmd.set_defaults(func=cmd_telemetry)
    telemetry_sub = telemetry_cmd.add_subparsers(dest="sub", metavar="<command>")
    telemetry_sub.add_parser("status", help="whether LADO sends them, and why not (default)")
    telemetry_sub.add_parser("on", help="send them")
    telemetry_sub.add_parser("off", help="send nothing, and drop what waits")
    telemetry_sub.add_parser("show", help="print exactly what the next send would post")
    # Internal: the detached sender (telemetry.kick).
    telemetry_sub.add_parser("send")

    stats_cmd = commands.add_parser(
        "stats", help="how you used LADO on this machine in a period; sends nothing"
    )
    period = stats_cmd.add_mutually_exclusive_group()
    period.add_argument(
        "--days", type=_positive_days, metavar="N", help="the last N days (default: 30)"
    )
    period.add_argument("--all", action="store_true", help="everything kept")
    stats_cmd.set_defaults(func=cmd_stats)

    model_server = commands.add_parser(
        "model-server", help="model servers in your network: what one is, and yours under names"
    )
    model_server.set_defaults(func=lambda _: model_server.print_help() or 0)
    model_server_sub = model_server.add_subparsers(
        dest="sub", metavar="<command>", parser_class=_ServerParser
    )
    model_server_probe = model_server_sub.add_parser(
        "probe",
        help="the server's type, its models and the agent CLIs that can use it",
        usage="%(prog)s [-h] [--key] address",  # --key takes no value
    )
    model_server_probe.add_argument(
        "address", help="e.g. 192.168.1.10:11434 or https://gw.example/llm (http:// if none)"
    )
    model_server_probe.add_argument(
        "--key",
        nargs="?",
        const=_NO_VALUE,
        help="the server asks for a key: asked without echo, or read from stdin; never given here",
    )
    model_server_probe.set_defaults(func=cmd_model_server_probe)
    model_server_add = model_server_sub.add_parser(
        "add",
        help="probe a server and save it under a name, with its key",
        usage="%(prog)s [-h] [--key] [--replace] name address",  # --key takes no value
    )
    model_server_add.add_argument("name", help='e.g. "LM Studio at home" (any case finds it)')
    model_server_add.add_argument(
        "address", help="e.g. localhost:1234 or https://gw.example/llm (http:// if none)"
    )
    model_server_add.add_argument(
        "--key",
        nargs="?",
        const=_NO_VALUE,
        help="the server asks for a key: asked without echo, or read from stdin; never given here",
    )
    model_server_add.add_argument(
        "--replace",
        action="store_true",
        help="change the address (and with --key the key) of a saved server; its models stay",
    )
    model_server_add.set_defaults(func=cmd_model_server_add)
    model_server_list = model_server_sub.add_parser(
        "list", help="the saved servers, without asking them"
    )
    model_server_list.set_defaults(func=cmd_model_server_list)
    model_server_remove = model_server_sub.add_parser(
        "remove",
        help="remove a saved server and its key; refused while a model uses it, unless "
        "--with-models",
    )
    model_server_remove.add_argument("name")
    model_server_remove.add_argument(
        "--with-models", action="store_true", help="remove the models that use it too"
    )
    model_server_remove.set_defaults(func=cmd_model_server_remove)

    from lado.git_servers import KIND_NAMES

    git_server = commands.add_parser(
        "git-server", help="your GitLab and GitHub Enterprise servers: agents reach them by token"
    )
    git_server.set_defaults(func=lambda _: git_server.print_help() or 0)
    git_server_sub = git_server.add_subparsers(
        dest="sub", metavar="<command>", parser_class=_ServerParser
    )
    git_server_add = git_server_sub.add_parser(
        "add",
        help="tell a server's kind by its API and save it with your token",
        # The address first: --token takes an optional value and would take it.
        usage="%(prog)s [-h] address --token [--kind {"
        + ",".join(KIND_NAMES)
        + "}] [--certificate FILE]",
    )
    git_server_add.add_argument(
        "address", help="e.g. gitlab.example.com or https://example.com/gitlab (https:// if none)"
    )
    git_server_add.add_argument(
        "--token",
        nargs="?",
        const=_NO_VALUE,
        help="asked without echo, or read from stdin; never given here",
    )
    git_server_add.add_argument(
        "--kind",
        choices=KIND_NAMES,
        help="save a server whose API cannot be asked from here as this kind, unchecked",
    )
    git_server_add.add_argument(
        "--certificate",
        metavar="FILE",
        help="the server's authority (PEM, from your IT department): trusted for it alone",
    )
    git_server_add.set_defaults(func=cmd_git_server_add)
    git_server_list = git_server_sub.add_parser(
        "list", help="the saved servers, without asking them"
    )
    git_server_list.set_defaults(func=cmd_git_server_list)
    git_server_check = git_server_sub.add_parser(
        "check", help="ask a saved server again with its token: does it still work?"
    )
    git_server_check.add_argument("address")
    git_server_check.set_defaults(func=cmd_git_server_check)
    git_server_remove = git_server_sub.add_parser(
        "remove", help="remove a saved server and its token"
    )
    git_server_remove.add_argument("address")
    git_server_remove.set_defaults(func=cmd_git_server_remove)
    git_server_author = git_server_sub.add_parser(
        "author",
        help="the name and email agents commit with: LADO's, or a server's repositories'",
        description="Without an address: LADO's own commit author, where no project or git "
        "server has one. Without options: show it.",
    )
    git_server_author.add_argument(
        "address", nargs="?", help="a saved git server; none: LADO's own author"
    )
    git_server_author.add_argument("--name", help="the author's name, with --email")
    git_server_author.add_argument("--email", help="the author's email, with --name")
    git_server_author.add_argument(
        "--clear",
        action="store_true",
        help="remove it: agents commit with the next author in line (LADO's, your git's)",
    )
    git_server_author.set_defaults(func=cmd_git_server_author)
    git_server_certificate = git_server_sub.add_parser(
        "certificate",
        help="the authority LADO and agents' git trust for a server alone",
        description="Without a file or --clear: show the server's certificate.",
    )
    git_server_certificate.add_argument("address")
    git_server_certificate.add_argument(
        "file", nargs="?", help="a PEM file of the authority (from your IT department); - stdin"
    )
    git_server_certificate.add_argument(
        "--clear", action="store_true", help="trust this computer's authorities for it again"
    )
    git_server_certificate.set_defaults(func=cmd_git_server_certificate)

    model_cmd = commands.add_parser(
        "model", help="your servers' models under names, and each agent CLI's default model"
    )
    model_cmd.set_defaults(func=lambda _: model_cmd.print_help() or 0)
    model_sub = model_cmd.add_subparsers(dest="sub", metavar="<command>")
    model_add = model_sub.add_parser(
        "add", help="save a model of a server under a name, checked against the server's list"
    )
    model_add.add_argument("name", help='e.g. "Fast" (any case finds it)')
    model_add.add_argument(
        "--cli", required=True, metavar="<cli>", help=f"one of {', '.join(providers.names())}"
    )
    model_add.add_argument(
        "--model", required=True, metavar="<model>", help="the model as the CLI names it"
    )
    model_add.add_argument(
        "--server", metavar="<server>", help="a saved model server's name (lado model-server list)"
    )
    model_add.set_defaults(func=cmd_model_add)
    model_list = model_sub.add_parser(
        "list", help="the saved models, running no CLI and asking no server"
    )
    model_list.set_defaults(func=cmd_model_list)
    model_remove = model_sub.add_parser(
        "remove", help="remove saved models, all or none; their servers stay"
    )
    model_remove.add_argument("names", nargs="+", metavar="name")
    model_remove.set_defaults(func=cmd_model_remove)
    model_default = model_sub.add_parser(
        "default", help="print the agent CLIs' default models, set one or clear it"
    )
    model_default.add_argument(
        "cli", nargs="?", metavar="<cli>", help=f"one of {', '.join(providers.names())}"
    )
    model_default.add_argument(
        "model", nargs="?", metavar="<model>", help="a saved model's name, or one of the CLI's own"
    )
    model_default.add_argument("--clear", action="store_true", help="back to the CLI's settings")
    model_default.set_defaults(func=cmd_model_default, default_parser=model_default)

    bug_report_cmd = commands.add_parser(
        "bug-report", help="print a bug report for a new GitHub issue, and open it"
    )
    bug_report_cmd.set_defaults(func=cmd_bug_report)

    # Internal: started by the agent CLIs of LADO agents.
    commands.add_parser("mcp")
    # The hook of an agent launched by an earlier LADO; a new launch runs lado.hook_entry.
    hook = commands.add_parser("hook")
    hook.add_argument("event")
    hook.add_argument("--session", required=True)
    hook.add_argument("--agent", required=True)
    hook.add_argument("--instance", required=True)
    hook.add_argument("--class", dest="kind")
    hook.add_argument("--limit", type=float)
    # A read-only agent's turn hooks: what the hook's client needs for its fingerprint.
    hook.add_argument("--read-only", nargs=2, metavar=("CWD", "REPO"))
    hook.add_argument("--stop", action="store_true")  # the agent's stop: starts no server
    # Internal: started by `lado start`, one per session (lado.loop).
    loop_cmd = commands.add_parser("loop")
    loop_cmd.add_argument("session")
    # Internal: the window of an agent that waits for its CLI's login (lado.login_wait).
    login_wait_cmd = commands.add_parser("login-wait")
    login_wait_cmd.add_argument("args", nargs=argparse.REMAINDER)

    try:
        args, more = parser.parse_known_args(argv)
    except SystemExit:  # --help, --version: argparse's output, flushed while we can see it
        if _output_closed():
            return CLOSED_OUTPUT
        raise
    taken = f"{args.command} {getattr(args, 'sub', None)}"
    if more and taken in _TAKES_NO_MORE:
        print(f"lado: {_TAKES_NO_MORE[taken]}", file=sys.stderr)
        return 1
    if more and hasattr(args, "quiet_parser"):  # words that may be a secret: not repeated
        args.quiet_parser.error("")
    if more:  # as parse_args says it
        parser.error(f"unrecognized arguments: {' '.join(more)}")
    if args.command == "mcp":
        from lado import mcp_stdio

        return mcp_stdio.main()
    if args.command == "hook":
        from lado import hook_entry

        read_only = tuple(args.read_only) if args.read_only else None
        return hook_entry.main(
            args.event,
            args.session,
            args.agent,
            args.instance,
            read_only,
            args.limit,
            args.kind,
            args.stop,
        )
    if args.command == "login-wait":
        from lado import login_wait

        login_wait.main(args.args)
        return 0  # not reached: it becomes the agent's CLI
    if args.command == "loop":
        # Never migrates: on another schema state.connect refuses, and the loop ends.
        return loop.run(args.session)
    if args.command is None:
        parser.print_help()
        return CLOSED_OUTPUT if _output_closed() else 0
    # No statistics sender from the sender itself, nor from `lado update`, which starts
    # nothing of its own after the installer (self_update), nor from `lado uninstall`,
    # which deletes LADO_HOME and the program: a kick or a journal line would make
    # LADO_HOME again (lado.uninstall), nor from `lado server`, which kicks every
    # KICK_EVERY while it runs (server/run.housekeeping): one at its exit could make
    # LADO_HOME again after an uninstall stopped it. Nor from `lado stats`, which promises
    # that it sends nothing.
    removes = args.command == "uninstall"
    serves = args.command == "server" and args.action is None
    kicks = args.command not in ("update", "stats") and not removes and not serves
    kicks = kicks and not (args.command == "telemetry" and args.sub == "send")
    try:
        sub = (args.command, getattr(args, "sub", None))
        if args.command not in NOT_MIGRATING and sub not in NOT_MIGRATING:
            runtime.migrate_if_safe()
        code = args.func(args)
        _flush_stdout()  # output still in the buffer fails here, not at the exit flush
        return code
    except (
        *runtime.REFUSALS,
        tmux.TmuxError,
        state.SchemaError,
        marketplaces.MarketplaceError,
    ) as exc:
        # The core's refusals, any tmux failure among them: the CLI keeps no journal of them.
        # A folder's or a clone's hint: what the human can do, before the notes: what undoing
        # a failed start could not do (runtime._undo).
        refusals = (runtime.FolderProblem, runtime.NoAuthor, clone.CloneError, scratch.ScratchError)
        hint = exc.hint if isinstance(exc, refusals) else None
        if isinstance(exc, runtime.MigrationFailed) and not removes:
            telemetry.record(f"cli:{_where(args)}", exc.__cause__)  # LADO's bug, no traceback
        lines = [str(exc), *(hint.lines() if hint else [])]
        for line in [*lines, *getattr(exc, "__notes__", [])]:
            print(f"lado: {line}", file=sys.stderr)
        return 1
    except Exception as exc:
        if isinstance(exc, BrokenPipeError) and _stdout_closed():
            _quiet_stdout()  # the reader stopped early (`| head`): a normal end
            return CLOSED_OUTPUT
        # Unexpected: journaled (lado.telemetry), then the traceback as before.
        if not removes:
            telemetry.record(f"cli:{_where(args)}", exc)
        raise
    finally:
        if kicks:  # a human's command: the statistics sender, when something is due
            telemetry.kick()


# A command whose output's reader closed it early (`lado log s | head`) ends as a standard
# tool killed by SIGPIPE does in a shell: quietly, exit 128 + SIGPIPE. Python ignores the
# signal and raises BrokenPipeError instead; restoring the signal would also end LADO quietly
# on a broken pipe to a child or a socket, a real error that must stay journaled.
CLOSED_OUTPUT = 128 + signal.SIGPIPE


def _flush_stdout() -> None:
    if sys.stdout is not None:  # None: started without a stdout at all
        sys.stdout.flush()


def _stdout_closed() -> bool:
    """Whether stdout's own reader has closed it, so its BrokenPipeError is that and not one
    of a pipe to another process. Poll reports POLLERR (Linux) or POLLHUP (macOS) for a pipe
    without a reader; else a second flush of the bytes left in the buffer fails the same
    way, which a write larger than the buffer, gone past it, leaves nothing to show. A check
    that cannot tell says no."""
    try:
        poller = select.poll()
        poller.register(sys.stdout.fileno(), select.POLLOUT)
        if any(events & (select.POLLERR | select.POLLHUP) for _, events in poller.poll(0)):
            return True
        sys.stdout.flush()
    except BrokenPipeError:
        return True
    except (AttributeError, ValueError, OSError):
        return False
    return False


def _quiet_stdout() -> None:
    """Stdout's descriptor onto /dev/null: what is left in its buffer, and the interpreter's
    flush at exit, go nowhere instead of an "Exception ignored" line on stderr."""
    null = os.open(os.devnull, os.O_WRONLY)
    try:
        os.dup2(null, sys.stdout.fileno())
    finally:
        os.close(null)


def _output_closed() -> bool:
    """Flushes stdout outside the command's journal (argparse's own output); True when its
    reader had closed it, which is then quiet."""
    try:
        _flush_stdout()
    except BrokenPipeError:
        if not _stdout_closed():
            raise
        _quiet_stdout()
        return True
    return False


def _where(args: argparse.Namespace) -> str:
    """The command a journal line names: the command, and its subcommand; never an
    argument."""
    sub = getattr(args, "sub", None)
    return f"{args.command} {sub}" if sub else args.command


if __name__ == "__main__":
    sys.exit(main())
