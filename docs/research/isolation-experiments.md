# Session isolation: the experiments

The experiments behind [the isolation plan](isolation-plan.md): what each asked, what the
done ones found, and which stage still needs the open ones. Each result keeps the
conditions and numbers a later stage relies on; the full reports, scripts and logs are in
the research before the cleanup, at commit
[`d59ab4a1`](https://github.com/ladohq/lado/tree/d59ab4a10f84b3bbfedfbfc9ec6b5799168a82aa/docs/research/session-isolation)
(`session-isolation/m0-e*.md`, the briefs `m0-experiments-brief.md` and
`gvisor-spike-*-brief.md`, the spike reports S1-S4 and `session-isolation.md`).

Names used here. **runc** is Docker's ordinary container runtime; **runsc** is gVisor's.
**The runner** is a container that runs the sessions' sandboxes. **R+net** is the nested
runner's profile of the spikes: a root runner with six capabilities (`SYS_ADMIN`,
`NET_ADMIN`, `NET_RAW`, `SETUID`, `SETGID`, `SETFCAP`), a user namespace and a netns per
sandbox. **R-uid** is E15's candidate. **Scheme B** is E14's network: a bridge per
session, the proxy in its own network, `DOCKER-USER` rules over the pool. The stages are
the plan's: **OS user** (a separate OS user or a container per session), **Runner** (the
runner apart from the panel), **Clusters** (several runners per panel), **Network** (the
allowlist and the keys outside the sandbox), **gVisor** (gVisor and isolation by default).

## Before M0: the gVisor spikes (rounds 1 and 2, 2026-11-25/26)

Docker Desktop on macOS (M2), Docker Engine on Linux x86 and arm64 (GitHub runners, 2
vCPU), Docker Engine in WSL2. Needed by: gVisor, Runner.

- runsc runs inside a plain container on every platform tried, nothing installed on the
  host: `cap_drop: [ALL]` plus the six capabilities of R+net, Docker's default seccomp plus
  `pivot_root` and `chroot` (narrower on Linux: the `CAP_SYS_ADMIN` block cut to `clone
  clone3 mount setns umount2 unshare`), `no-new-privileges`, `init: true`, the
  `ip_forward` sysctl. AppArmor `lado-runner-lite` is **required** on hosts with AppArmor
  (loading it needs host root); it still allows any `mount`.
- Inside the sandbox git with worktrees, tmux `-L lado`, uv, npm, gcc, the four CLIs and
  inotify work; Codex's own sandbox (bwrap) works too. Sandboxes do not see each other.
- Cost: CPU 1.0×; LADO's tests 2-3× (4.5× on arm64); on a bind or a volume `git status`
  7.8× on Linux (ext4 bind) and 11.2× in WSL2 (named volume), the macOS volume not
  measured; a macOS bind (VirtioFS) is 21× slower even without gVisor; a bind from `C:\`
  breaks git, CRLF is a trap. Medians of three runs on 2 vCPU; the ratio moved about 2×
  between two VMs.
- Profile R (rootless runsc, one shared uid) is out: a process of the runner's uid can
  `ptrace` every sentry. The "proxy only" network rules hold against root over IPv4 only.
- The `kvm` platform was slower than systrap on nested virtualization; Kata needs host
  changes and does not run under Docker Desktop: both only options on bare metal.
- Traps: runsc's release is a tarball (`gvisor-bin/` beside `runsc`); a netns per run; the
  rootfs unpacked by the image build, not the runner (no `CAP_CHOWN`); a bind folder must
  belong to the sandbox's uid; `runsc do` with a network needs `--privileged`, so `runsc
  run`.

## Done

| # | Question | Result and conclusion | Needed by |
|---|---|---|---|
| E14 | runsc as Docker's runtime on the host (a container per session, `--runtime=runsc`) against the nested runner, on an own Linux server | **Passed.** One installer step: download with sha512, unpack to `/usr/local/bin`, `runsc install`, restart dockerd (≈ 11 s; containers without a restart policy die). Isolation as nested R+net **only with `INPUT`/`ip6tables` REJECT from the session bridges** (else sessions reach the host's services); the rules do not survive a reboot, so the launching component installs them at its start, over a fixed subnet pool and bridge-name prefix, and `lado doctor` checks them. Speed equal to nested (0.96-1.01×), compatibility 29/29. Network scheme B; Docker's DNS does not work under runsc, so the proxy is reached by IP. The launching component holds `docker.sock`, root on the host (`default-runtime: runsc` does not stop `--runtime=runc`): a trusted part of the host with a narrow API ("start session X" with fixed parameters), never handed to an untrusted party. AppArmor does not apply to runsc's processes: T5 there rests on gVisor alone | Runner, gVisor |
| E9 | The runc step: a container per session without gVisor, as isolated as under runsc? | **Strict threshold failed; softened** by the human (2026-11-27) to "access closed; leaks that only identify the machine are acceptable". On a Linux host's Docker a runc session needs `--dns 192.0.2.1 --cap-drop NET_RAW --tmpfs /sys/devices/virtual/dmi:ro` and scheme B with `INPUT`/`ip6tables` REJECT; the host's `boot_id` and overlay2 paths in mountinfo stay visible (accepted). Docker's default capabilities do include `NET_RAW` for runc. Under runc `codex sandbox`, bwrap and `unshare -U` do not work: the container is Codex's sandbox, and the UI and `lado doctor` say so. Nested runc in R+net does not start (needs `SYS_PTRACE`, `SYS_CHROOT`, `keyctl`), so on Docker Desktop there is no runc step | OS user, Runner |
| E3 | The proxy and the Agent API gateway inside the runner: safe, or a container of their own? | **Passed: a strict proxy may live inside the runner.** Strict means CONNECT only, strict head parsing and limits, the allowlist before DNS, every resolved address global and the connection made to the checked address, no IP literals, ports from a list, its own uid. An open proxy is a hole anywhere and inside the runner bridges sandboxes, so **the proxy is strict from day one**: even a watching proxy with no allowlist yet runs under its own uid with owner rules and the address check before connecting. Second layer: `iptables -m owner` OUTPUT rules on the proxy's uid (no private, loopback or link-local addresses except Docker's DNS `127.0.0.11`). **Per-sandbox connection limits** (one client took all 256 slots; the neighbour got 503). `ip6tables` REJECT from `veth+` is required (else IPv6 link-local reaches the runner's services even under runsc). The gateway: only its own port open from `veth+`, nothing else on `0.0.0.0`/`[::]`, strict parsing, its own token check and per-sandbox limits, answering each sandbox only on its own veth address. E3's test table is kept as the proxy's regression suite | Network, Runner, OS user (the watching proxy) |
| E15 | Rootless runsc with a uid of its own per sandbox: is ptrace between sandboxes closed and does the network work? | **Passed: candidate profile R-uid.** The runner's root with `SETUID`, `SETGID`, `NET_ADMIN` only; seccomp Docker default + `clone`, `clone3`, `unshare`, `setns`, `mount`, `umount2`, `pivot_root`, `chroot`; AppArmor `lado-runner-lite` with `userns,` (no host sysctl change on Ubuntu 24.04; `docker-default` does not fit). Each sandbox under its own host uid (2001, 2002, …, reused only after a full stop), rootless runsc `--network=host` in a netns held by `unshare -U -r -n`; bundle, state and `/work` 700 of that uid; stopped as that uid (no `CAP_KILL`). Signals, ptrace, memory, environ, root and fds between sandboxes closed; 0/54 network holes. Costs: the host kernel's TCP stack instead of gVisor's netstack; agents must run as uid 1000 (root inside loses bwrap). Not checked: an escape with the sentry's own-userns capabilities, which of the 8 seccomp calls are needed, speed. R-uid or R+net is decided at the gVisor stage (Q5) | gVisor |
| E10 | A separate uid for the agents' processes in today's Docker image | **Passed with conditions.** tmux, git in a bind-mounted repository, the four CLIs and `uv run` work as a second uid. Conditions: (1) **after M2**: hooks and `lado mcp` must not open `lado.db` themselves; (2) `LADO_HOME` and LADO's home `700` (done in 0.50.0, M1-10); (3) **the agent's own HOME** (`700`) with the CLIs' configs, `CLAUDE_CONFIG_DIR` and `NPM_CONFIG_PREFIX` overridden, the logins moved to the agent or passed as variables. A bind-mounted repository needs ACLs on the host: layout A (LADO the human's uid, the agents their own, ACLs set by the installer or `lado doctor --fix`); a shared group fails for the host's later files, and layout B breaks LADO's own `git worktree add`. Starting as the agent: a narrow setuid helper (`root:lado 4750`, can only become the agent) or a sudo rule, neither under `no-new-privileges` or gVisor (there the runtime sets the uid: `docker exec -u`, `runsc exec --user`). tmux: the agent's server, LADO joins with `server-access -a lado` (tmux ≥ 3.3). `/run/secrets` is open to the agent's uid when mounted with its owner. Agents see LADO's command lines in `ps` (hence M2b-12). `codex sandbox` as the second user needs user namespaces (not under runc's default seccomp) and a writable HOME. LADO's image under runsc stops at the entrypoint's sudo step. Not checked: Docker Desktop's bind mounts (ACLs over virtiofs), real logins | OS user, Runner |

## Open

Each waits for the stage named; the stage's review decides whether it is still needed and
writes its threshold again.

| # | Question | Needed by |
|---|---|---|
| E1 | The real speed of a session: a supervisor and a worker on a fake endpoint and `make test-integration` in runc and runsc, on a volume and a bind; 8+ dedicated vCPU, 10 interleaved runs, median and spread, plus a Mac on an M chip. Thresholds: the read-only role's fingerprint over 2 s → it becomes asynchronous; runsc over 3× slower than runc on the integration tests → runsc only by choice | OS user (bind or volume by default), gVisor |
| E2 | Density: 1, 3 and 6 sessions; memory, start time, disk; a shared read-only rootfs. 3 do not fit with the default settings → a shared rootfs and an installer warning | OS user (container per session), gVisor |
| E4 | Logins in a sandbox: Codex device login per session; Claude `setup-token` and pasting the code; one Claude subscription in two sandboxes over a refresh. A shared Claude login breaks → a login per sandbox for Claude too | OS user, Network (logins per sandbox) |
| E7 | Where containers run at all: Engine 29, Fedora with SELinux, rootless Docker, userns-remap. Does not work → `lado doctor` says so and the mode is not offered there | OS user, gVisor |
| E8 | cgroup limits per sandbox under runsc in the nested runner (R+net and R-uid). For a container per session E9 and E14 already showed Docker's limits work | gVisor |
| E11 | Hook and MCP latency over a network against the CLIs' hook limits (20 s, 60 s). Does not fit → asynchronous hooks first | Runner, Clusters |
| E12 | Each CLI continuing its conversation after its process or runner restarts. Claude or Codex cannot → isolation by default is blocked; a CLI that cannot is labelled loudly ("the conversation starts over") | OS user (restarts), gVisor |
| E13 | Docker Sandboxes as the path for macOS and Windows: VM isolation with nothing installed beyond Docker Desktop, the CLIs and network control working → a candidate external provider; otherwise closed | OS user, gVisor |
| E6 | Round 3 of the spikes: Docker Desktop under Windows (`docker compose` from PowerShell with a relative seccomp path, a CRLF checkout, file sharing from `C:\`, `host.docker.internal` past the proxy, ECI refusing `cap_add`/`security_opt`, Hyper-V, a Docker Desktop restart). The path from PowerShell fails → the installer is fixed first | gVisor |

**Struck.** E5 (confirm gVisor's poll and PTY fixes are in release-20261123.0, with a short
tmux and PTY regression): a pin chosen now would be stale by the gVisor stage, which picks
its runsc release and runs that regression as part of its own work.

## Gaps the spikes left (for the gVisor stage)

The narrow seccomp profile was checked on Engine 28.0.4 only and must be rebuilt on each
engine's default (how LADO ships and updates it is open); narrowing AppArmor's `mount` and
loading it where `apparmor_parser` is missing; not tested: Podman, Kubernetes with a
gVisor RuntimeClass, the `kvm` platform and Kata or Firecracker on bare metal, Apple
`container`; the effect of denying `io_uring` on teardown.
