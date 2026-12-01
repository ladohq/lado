#!/usr/bin/env bash
# PROTOTYPE (LAD-339, never merged): the Agent API end to end.
#
#   prototype/run.sh                  agents in Docker containers (needs Docker)
#   MODE=host prototype/run.sh        agents on this machine, through the socket (no Docker)
#   MODE=fakedocker prototype/run.sh  the containers' `docker run` played on this machine by
#                                     prototype/fake_docker.py (no Docker)
#   PROTO_KEEP_BASE=1                 keep python:3.12-slim at the end when this run pulled it
#   PROTO_API=tcp                     the agents use the TCP port, not the socket
#   OUTAGE=1                          then stop the server under a running session and
#                                     start it again (prototype/outage.py)
#
# Everything goes into one new folder (printed first): LADO_HOME, the trial repository,
# logs. Its own tmux socket and port; the Docker image and containers carry the label
# lado-proto=lad-339. On exit (also Ctrl-C or a failure) it stops what it started and
# removes the folder, the containers and the image (KEEP=1 keeps the folder and the image).
# The image is made by `docker run` + `docker commit`, not `docker build`: no build cache
# is left behind.
set -euo pipefail

MODE="${MODE:-docker}"
PORT="${PORT:-0}"              # the UI server's port (0: a free one), 127.0.0.1 only
API_PORT="${API_PORT:-18766}"  # the Agent API's TCP port, used when the socket cannot be
IMAGE="lado-proto:lad-339"
BASE="python:3.12-slim"         # the image is made from it
LABEL="lado-proto=lad-339"
SESSION="proto"
CLONE="$(cd "$(dirname "$0")/.." && pwd)"

# Nothing of the caller's LADO or agent logins: names only, never values.
leftover="$(env | grep -E '^(LADO_|OPENROUTER|ANTHROPIC|CLAUDE_CODE)' | cut -d= -f1 || true)"
if [ -n "$leftover" ]; then
  echo "unset for this run: $(echo $leftover)"
  for name in $leftover; do unset "$name"; done
fi
# Nor the human's GitHub login: lado_proto.py switches the takeover off; this is in case.
for name in GH_TOKEN GITHUB_TOKEN GH_ENTERPRISE_TOKEN GITHUB_ENTERPRISE_TOKEN; do
  [ -n "${!name:-}" ] && echo "unset for this run: $name"
  unset "$name"
done

WORK="$(mktemp -d "${PROTO_TMP:-/tmp}/lado-proto.XXXXXX")"
WORK="$(cd "$WORK" && pwd -P)"  # /tmp is /private/tmp on macOS
export PROTO_WORK="$WORK"
export LADO_HOME="$WORK/home"
export LADO_TMUX_SOCKET="lado-proto-$$"
export LADO_AGENT_ENV=inherit   # agents get this script's environment, not a login shell's
export LADO_NO_UPDATE_CHECK=1 LADO_TELEMETRY=0 LADO_GUIDE=0
mkdir -p "$LADO_HOME" "$WORK/agent-home" "$WORK/gh-config"
export GH_CONFIG_DIR="$WORK/gh-config"  # an empty one: `gh` here has no login
REPO="$WORK/repo"
PY="$CLONE/.venv/bin/python"
LADO=("$PY" "$CLONE/prototype/lado_proto.py")
case "$MODE" in
  docker) DOCKER=docker ;;
  fakedocker) DOCKER="$CLONE/prototype/fake_docker.py" ;;
  host) DOCKER="" ;;
  *) echo "MODE is docker, fakedocker or host"; exit 1 ;;
esac
echo "mode: $MODE; folder: $WORK; tmux socket: $LADO_TMUX_SOCKET; port: $PORT"

SERVER_PID=""
cleanup() {
  code=$?
  set +e
  echo "cleanup:"
  if [ -n "$SERVER_PID" ]; then
    LADO_AGENT_API= "${LADO[@]}" stop --all >/dev/null 2>&1
    kill "$SERVER_PID" 2>/dev/null; wait "$SERVER_PID" 2>/dev/null
    # After OUTAGE=1 the server is not this shell's child: wait for its end, or it makes its
    # LADO_HOME again after the folder is removed.
    for _ in $(seq 100); do kill -0 "$SERVER_PID" 2>/dev/null || break; sleep 0.1; done
  fi
  tmux_socket="${TMUX_TMPDIR:-/tmp}/tmux-$(id -u)/$LADO_TMUX_SOCKET"
  tmux -L "$LADO_TMUX_SOCKET" kill-server 2>/dev/null
  rm -f "$tmux_socket"  # tmux leaves its socket file behind
  if [ -n "$DOCKER" ]; then
    left="$("$DOCKER" ps -a -q --filter "label=$LABEL")"
    [ -n "$left" ] && "$DOCKER" rm -f $left >/dev/null && echo "  removed containers: $left"
    if [ "${KEEP:-0}" != 1 ] && "$DOCKER" image inspect "$IMAGE" >/dev/null 2>&1; then
      "$DOCKER" image rm -f "$IMAGE" >/dev/null && echo "  removed the image $IMAGE"
    fi
    if [ "${BASE_PULLED:-0}" = 1 ]; then
      if [ "${PROTO_KEEP_BASE:-0}" = 1 ]; then
        echo "  kept $BASE, pulled by this run (PROTO_KEEP_BASE=1)"
      else
        "$DOCKER" image rm "$BASE" >/dev/null && echo "  removed $BASE, pulled by this run"
      fi
    fi
    echo "  Docker's disk use now:"
    "$DOCKER" system df | sed 's/^/    /'
  fi
  if [ "${KEEP:-0}" = 1 ]; then echo "  kept $WORK"; else rm -rf "$WORK"; fi
  echo "  done (exit $code)"
  exit $code
}
trap cleanup EXIT INT TERM

[ -x "$PY" ] || { echo "no $PY: run 'uv sync' in $CLONE first"; exit 1; }
command -v tmux >/dev/null || { echo "tmux is needed"; exit 1; }

# The trial repository, with its own commit author.
git init -q -b main "$REPO"
git -C "$REPO" config user.name "LADO Prototype"
git -C "$REPO" config user.email "prototype@lado.invalid"
echo "trial" > "$REPO/README.md"
git -C "$REPO" add README.md && git -C "$REPO" commit -q -m "Trial repository"

if [ "$MODE" = docker ]; then
  command -v docker >/dev/null || { echo "docker is needed (or MODE=host)"; exit 1; }
fi
if [ -n "$DOCKER" ]; then
  export LADO_AGENT_API_TCP="127.0.0.1:$API_PORT"
fi
if [ -n "$DOCKER" ]; then
  # Every docker call goes through "$DOCKER": in MODE=fakedocker, fake_docker.py refuses
  # any subcommand or flag not confirmed for Docker 29.x, and plays only this image's runs.
  echo "Docker's disk use before the run:"
  "$DOCKER" system df | sed 's/^/  /'
  "$DOCKER" image inspect "$BASE" >/dev/null 2>&1 || BASE_PULLED=1
  t0=$(date +%s)
  # A container of the base image installs git and this clone's LADO, then becomes the image.
  # `docker build` would leave its build cache, which only a global prune removes.
  maker="lado-proto-image-$$"
  "$DOCKER" run --name "$maker" --label "$LABEL" -v "$CLONE:/src:ro" "$BASE" sh -c '
    set -e
    apt-get update -qq && apt-get install -y -qq --no-install-recommends git >/dev/null
    rm -rf /var/lib/apt/lists/*
    mkdir -p /opt/lado
    cp -R /src/pyproject.toml /src/README.md /src/src /src/prototype /opt/lado/
    pip install -q --no-cache-dir --root-user-action=ignore /opt/lado' >"$WORK/image.log" 2>&1 \
    || { cat "$WORK/image.log"; echo "the image could not be made"; exit 1; }
  "$DOCKER" commit --change 'ENTRYPOINT ["/opt/lado/prototype/entry.sh"]' \
    --change 'CMD ["python"]' --change "LABEL $LABEL" "$maker" "$IMAGE" >/dev/null
  "$DOCKER" rm "$maker" >/dev/null
  echo "image made in $(( $(date +%s) - t0 )) s (docker run + commit, no build cache)"
fi

"${LADO[@]}" server --port "$PORT" >"$WORK/server.log" 2>&1 &
SERVER_PID=$!
for _ in $(seq 100); do [ -S "$LADO_HOME/agent-api.sock" ] && break; sleep 0.1; done
[ -S "$LADO_HOME/agent-api.sock" ] || { cat "$WORK/server.log"; echo "no Agent API socket"; exit 1; }
grep "Agent API" "$WORK/server.log"

if [ -n "$DOCKER" ]; then
  # Can the agent's uid in a container reach the socket of the host? Docker Desktop may not
  # pass it through, or show it as root's. The probe runs as the agents do (entry.sh).
  AS_AGENT=(-e "LADO_PROTO_UID=$(id -u)" -e "LADO_PROTO_GID=$(id -g)")
  TCP_HOST=host.docker.internal; [ "$MODE" = fakedocker ] && TCP_HOST=127.0.0.1
  if [ "${PROTO_API:-unix}" = unix ]; then
    echo "the socket on this machine before the probe: $(ls -l "$LADO_HOME/agent-api.sock")"
    if "$DOCKER" run --rm --label "$LABEL" "${AS_AGENT[@]}" -e LADO_PROTO_SAY=1 \
        -v "$LADO_HOME/agent-api.sock:/run/lado/agent-api.sock" \
        -e LADO_AGENT_API=unix:/run/lado/agent-api.sock "$IMAGE" \
        python /opt/lado/prototype/bench.py health; then
      API=unix
    else
      echo "the agent's uid in a container cannot use the Unix socket; trying TCP through $TCP_HOST"
    fi
    echo "the socket on this machine after the probe: $(ls -l "$LADO_HOME/agent-api.sock")"
  else
    echo "PROTO_API=tcp: the agents use TCP through $TCP_HOST (the socket is not tried)"
  fi
  if [ "${API:-}" != unix ]; then
    API="tcp:$TCP_HOST:$API_PORT"
    "$DOCKER" run --rm --label "$LABEL" "${AS_AGENT[@]}" \
      --add-host host.docker.internal:host-gateway \
      -e LADO_AGENT_API="$API" "$IMAGE" python /opt/lado/prototype/bench.py health
  fi
  IMAGE_JSON="\"$IMAGE\""
else
  API=unix
  IMAGE_JSON=null
fi
mkdir -p "$LADO_HOME/fake-agents"
cat >"$LADO_HOME/proto-container.json" <<EOF
{"image": $IMAGE_JSON, "api": "$API", "agents": "all", "docker": "$DOCKER",
 "mounts": ["$CLONE/tests", "$LADO_HOME/fake-agents"], "agent_home": "$WORK/agent-home"}
EOF
echo "agents reach the Agent API by: $API"

echo "latency of one call (client in a fresh process, the call, its end):"
if [ -n "$DOCKER" ]; then
  BENCH_API="unix:/run/lado/agent-api.sock"; [ "$API" = unix ] || BENCH_API="$API"
  "$DOCKER" run --rm --label "$LABEL" "${AS_AGENT[@]}" \
    --add-host host.docker.internal:host-gateway \
    -v "$LADO_HOME/agent-api.sock:/run/lado/agent-api.sock" \
    -e LADO_AGENT_API="$BENCH_API" "$IMAGE" python /opt/lado/prototype/bench.py all
else
  LADO_AGENT_API="unix:$LADO_HOME/agent-api.sock" "$PY" "$CLONE/prototype/bench.py" all
fi

"$PY" "$CLONE/prototype/bench.py" inprocess

"$PY" "$CLONE/prototype/drive.py" "$REPO" "$SESSION"

echo "lado mcp's first answers, for the running supervisor (a token of its launch):"
read -r B_SESSION B_AGENT B_INSTANCE B_TOKEN < <("$PY" -c '
import sys; from lado import agent_token, state
me = state.get_agent(sys.argv[1], "supervisor")
print(me.session, me.name, me.instance, agent_token.mint(me.session, me.name, me.instance))
' "$SESSION")
(
  export LADO_SESSION="$B_SESSION" LADO_AGENT="$B_AGENT" LADO_INSTANCE="$B_INSTANCE"
  export LADO_AGENT_TOKEN="$B_TOKEN"
  "$PY" "$CLONE/prototype/bench.py" mcp
  if [ -n "$DOCKER" ]; then
    "$DOCKER" run --rm --label "$LABEL" "${AS_AGENT[@]}" \
      --add-host host.docker.internal:host-gateway \
      -v "$LADO_HOME/agent-api.sock:/run/lado/agent-api.sock" -e LADO_AGENT_API="$BENCH_API" \
      -e LADO_SESSION -e LADO_AGENT -e LADO_INSTANCE -e LADO_AGENT_TOKEN \
      "$IMAGE" python /opt/lado/prototype/bench.py mcp
  else
    mkdir -p "$WORK/bench-home"
    sock="$LADO_HOME/agent-api.sock"
    HOME="$WORK/bench-home" LADO_AGENT_API="unix:$sock" LADO_HOME= \
      "$PY" "$CLONE/prototype/bench.py" mcp
  fi
)

if [ "${OUTAGE:-0}" = 1 ]; then
  git clone -q "$REPO" "$WORK/repo2"
  "$PY" "$CLONE/prototype/outage.py" "$WORK/repo2" outage "$SERVER_PID" | tee "$WORK/outage.log"
  SERVER_PID="$(sed -n 's/^OUTAGE SERVER //p' "$WORK/outage.log")"
fi

echo "the Agent API's own time per call (server side, ms):"
"$PY" "$CLONE/prototype/bench.py" server-log "$LADO_HOME/agent-api.log"
echo "written without LADO_HOME by the agents' side:"
case "$MODE" in
  docker) echo "  (inside the containers, gone with them; see the findings)" ;;
  fakedocker) (cd "$WORK" && find . -path './container-home-*' -mindepth 2 -maxdepth 3 \
                 | sed 's/^/  /') || true ;;
  host) (cd "$WORK/agent-home" && find . -mindepth 1 -maxdepth 2 | sed 's/^/  /') || true ;;
esac
echo "hooks.log and the error journal of the server's LADO_HOME:"
# The bench's hooks run as bench/bench without a launch token: its lines are noise.
NOISE="hook bench/bench: no agent token"
if [ -f "$LADO_HOME/hooks.log" ]; then
  echo "  ($(grep -c "$NOISE" "$LADO_HOME/hooks.log" || true) lines of the bench's '$NOISE' left out)"
fi
for f in hooks.log errors.jsonl; do
  [ -f "$LADO_HOME/$f" ] && { grep -v "$NOISE" "$LADO_HOME/$f" || true; } | sed 's/^/  /' | tail -20
done
echo "the server's log on taking logins (must be none):"
grep -iE "took your|login" "$WORK/server.log" | sed 's/^/  /' || echo "  none"
if [ -f "$WORK/outage.log" ] && grep -q "FINDING" "$WORK/outage.log"; then
  echo "PROTOTYPE RUN OK, with the OUTAGE finding above (messages lost after the outage)"
else
  echo "PROTOTYPE RUN OK"
fi
