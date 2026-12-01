#!/bin/sh
# PROTOTYPE (LAD-339): the agent container's entry (the image of prototype/run.sh).
set -e
# The fake agent's config names the host's interpreter (its venv's python): the same path
# here is this image's Python, which has LADO installed.
if [ -n "$LADO_PROTO_HOST_PYTHON" ] && [ ! -e "$LADO_PROTO_HOST_PYTHON" ]; then
  mkdir -p "$(dirname "$LADO_PROTO_HOST_PYTHON")"
  ln -s "$(command -v python)" "$LADO_PROTO_HOST_PYTHON"
fi
# The mounted folders belong to the host's user: git must not refuse them. The container's
# own system config, nothing of the host's.
git config --system --add safe.directory '*'
export HOME=/home/agent
mkdir -p "$HOME"
if [ -n "$LADO_PROTO_UID" ] && [ "$LADO_PROTO_UID" != 0 ]; then
  chown "$LADO_PROTO_UID:$LADO_PROTO_GID" "$HOME"
  groups="--clear-groups"
  # Docker Desktop shows a bind-mounted socket as root:root 0660 whatever it is on the host:
  # the agent's uid could not connect. Give it to that uid (on Linux it is the host's file,
  # already the host user's: no change); else keep the socket's group for the agent.
  sock=/run/lado/agent-api.sock
  if [ -S "$sock" ]; then
    was="$(stat -c '%u:%g %a' "$sock")"
    if [ "$(stat -c %u "$sock")" = "$LADO_PROTO_UID" ]; then
      how="already the agent's"
    elif chown "$LADO_PROTO_UID:$LADO_PROTO_GID" "$sock" 2>/dev/null \
        && [ "$(stat -c %u "$sock")" = "$LADO_PROTO_UID" ]; then
      how="chown to the agent"
    else
      groups="--groups=$(stat -c %g "$sock")"
      how="chown refused: the agent keeps the socket's group"
    fi
    [ -n "$LADO_PROTO_SAY" ] && echo "entry: socket $was -> $(stat -c '%u:%g %a' "$sock"): $how" >&2
  fi
  exec setpriv --reuid="$LADO_PROTO_UID" --regid="$LADO_PROTO_GID" $groups "$@"
fi
exec "$@"
