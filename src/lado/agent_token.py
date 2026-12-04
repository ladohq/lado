"""The token of an agent's launch: which session, agent and launch (`agents.instance`) it is.

Every launch gets `LADO_AGENT_TOKEN` among LADO's variables (lado.providers.base.agent_env),
so it travels only in the launch file `env.json`, never in a command line, the tmux
server's environment or a CLI's config file; `lado hook`, `lado mcp` and the login wait get
it from the CLI's environment and check it (`refusal`) before they act for the identity
their arguments or environment name. A token is `v1.<key id>.<payload>.<mac>`: the payload
the base64url of the JSON `[session, agent, instance]`, the mac an HMAC-SHA256 of
`v1|<key id>|<payload>` under LADO's key `LADO_HOME/agent-api/keys/<key id>`, made by the
first `mint`. The same launch always gets the same token.

What it proves: that LADO made it for that launch. Every agent runs as LADO's user and can
read another agent's environment or `LADO_HOME`, so it does not keep one agent from passing
for another; a separate user for the agents would. Keys are never rotated: the key id
leaves room for it.
"""

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
from collections.abc import Callable, Mapping
from pathlib import Path

from lado import agent_client, state

VARIABLE = agent_client.TOKEN_VARIABLE
VERSION = "v1"
KEY_ID = re.compile(r"[0-9a-f]{16}")
MISSING_MARKER = "token-missing"  # in the agent's config folder: the no-token line is written
# In the agent's config folder: the key id of its launch's token (record_key), which tells
# its key gone from a token of an invented key id (key_gone).
KEY_RECORD = "token-key"

# Why a token is refused, beyond its fixed reason, when the reason has a way out.
_WAY_OUT = {
    "unknown key": "the key that signed it is gone from LADO_HOME/agent-api/keys or cannot "
    "be read; restart the session: lado stop, then lado start",
}


class Refused(Exception):
    """A token that confirms nothing; its text is a fixed reason, never the token."""


def keys_dir() -> Path:
    return state.home() / "agent-api" / "keys"


def mint(session: str, agent: str, instance: str) -> str:
    key_id, key = _current_key()
    claims = json.dumps([session, agent, instance], separators=(",", ":"), ensure_ascii=False)
    payload = _b64(claims.encode())
    return f"{VERSION}.{key_id}.{payload}.{_mac(key, key_id, payload)}"


def verify(token: str) -> tuple[str, str, str]:
    """The session, agent and instance `token` was made for; Refused when it was not made
    by this LADO's key. Makes no key."""
    parts = token.split(".")
    if len(parts) != 4 or not all(parts):
        raise Refused("malformed")
    version, key_id, payload, mac = parts
    if version != VERSION:
        raise Refused("unknown version")
    if not KEY_ID.fullmatch(key_id):
        raise Refused("malformed")  # before any file is opened: an id is never a path
    key = _read_key(key_id)
    if not hmac.compare_digest(mac.encode(), _mac(key, key_id, payload).encode()):
        raise Refused("bad signature")
    try:
        claims = json.loads(_unb64(payload))
    except ValueError as exc:  # binascii.Error and UnicodeDecodeError are ValueErrors
        raise Refused("malformed") from exc
    if not (isinstance(claims, list) and len(claims) == 3):
        raise Refused("malformed")
    if not all(isinstance(claim, str) for claim in claims):
        raise Refused("malformed")
    return claims[0], claims[1], claims[2]


def refusal(
    where: str,
    env: Mapping[str, str],
    session: str,
    agent: str,
    instance: str | None,
    mark: Callable[[], bool | None] | None = None,
) -> str | None:
    """Why the entry `where` (`hook`, `mcp`, `login-wait`) must not act for `session`'s
    `agent` of launch `instance` (None: any launch of it) by the token in `env`, or None to
    go on. A refusal goes to hooks.log and the error journal: it is a forgery, LADO's own
    mistake or a key file lost under running agents (its reason then says to restart the
    session), never a refusal LADO prints for a user's act. No token is an agent launched by
    an earlier LADO: it goes on, with one line in hooks.log per launch. `mark` (a hook's):
    called when the launch's key is gone (key_gone); False from it, the launch was marked
    for it before, leaves the refusal out of the journal."""
    token = env.get(VARIABLE)
    if not token:
        _missing(where, session, agent)
        return None
    try:
        claims = verify(token)
        if not matches(claims, session, agent, instance):
            raise Refused("another launch")
    except Refused as exc:
        marked = mark() if mark is not None and key_gone(str(exc), token, session, agent) else None
        return refused(where, session, agent, exc, journal=marked is not False)
    return None


def matches(claims: tuple[str, str, str], session: str, agent: str, instance: str | None) -> bool:
    """Whether a token's `claims` are of `session`'s `agent` and of its launch `instance`
    (None: any launch of it): one rule for every entry, in one process and in the server."""
    return claims[:2] == (session, agent) and (instance is None or claims[2] == instance)


def refused(where: str, session: str, agent: str, exc: Refused, journal: bool = True) -> str:
    """Log and journal (unless not `journal`) the refusal of a token by the entry `where` for
    `session`'s `agent`, as `refusal` does; its reason with its way out."""
    why = explained(str(exc))
    _log(f"{where} {session}/{agent}: agent token refused: {why}")
    if journal:
        from lado import telemetry

        telemetry.record(f"{where}:token", exc, None, session, agent)
    return why


def explained(reason: str) -> str:
    """A refusal's fixed reason with its way out, when it has one, for a log line."""
    return f"{reason}: {_WAY_OUT[reason]}" if reason in _WAY_OUT else reason


def _missing(where: str, session: str, agent: str) -> None:
    """The no-token line, once per launch: the agent's config folder is written anew at each
    launch, and removed when it stops. Without the folder it is written each time."""
    try:
        fd = os.open(_config_path(session, agent) / MISSING_MARKER, os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return
    except OSError:
        pass
    else:
        os.close(fd)
    _log(
        f"{where} {session}/{agent}: no agent token: launched by an earlier LADO, accepted"
        " until its next launch"
    )


def record_key(folder: Path, token: str) -> None:
    """Write the key id of the launch's `token` into its config `folder` (KEY_RECORD, 600):
    the folder is written anew at each launch and removed when the agent stops."""
    fd = os.open(folder / KEY_RECORD, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(fd, 0o600)
    with os.fdopen(fd, "w") as file:
        file.write(token.split(".")[1])


def key_gone(reason: str, token: str | None, session: str, agent: str) -> bool:
    """Whether a refusal of `token` for `reason` says that the key of `session`'s `agent`'s
    launch is gone or unreadable: "unknown key" for the key id its launch recorded. A token
    of an invented key id, a launch from before the record or another reason is not."""
    if reason != "unknown key" or not token:
        return False
    parts = token.split(".")
    if len(parts) != 4 or not KEY_ID.fullmatch(parts[1]):
        return False
    try:
        recorded = (_config_path(session, agent) / KEY_RECORD).read_text().strip()
    except (OSError, UnicodeDecodeError):
        return False
    return hmac.compare_digest(recorded, parts[1])


def _config_path(session: str, agent: str) -> Path:
    """lado.providers.base.config_path, without the providers' imports."""
    return state.home() / "agents" / session / agent


def _log(text: str) -> None:
    from lado import telemetry  # as lado.hooks._log; lado mcp's front loads it only here

    telemetry.bounded_append(state.home() / "hooks.log", f"{text}\n")


def _current_key() -> tuple[str, str]:
    """The key whose id sorts first among those that can be read; with none, a new one, so a
    session started anew goes on after its key was lost (the refusal's way out)."""
    keys = keys_dir()
    ids = (
        sorted(p.name for p in keys.iterdir() if KEY_ID.fullmatch(p.name)) if keys.is_dir() else []
    )
    for key_id in ids:
        try:
            return key_id, _read_key(key_id)
        except Refused:
            continue
    return _make_key()


def _make_key() -> tuple[str, str]:
    """A new key, its folders 700 whatever the umask; linked to its name once written, so
    no reader sees half of it. Two processes at once may make two: both verify."""
    keys = keys_dir()
    keys.mkdir(mode=0o700, parents=True, exist_ok=True)
    keys.parent.chmod(0o700)
    keys.chmod(0o700)
    key_id, key = secrets.token_hex(8), secrets.token_hex(32)
    temp = keys / f".{key_id}.{secrets.token_hex(4)}.tmp"
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w") as file:
            file.write(f"{key}\n")
        os.link(temp, keys / key_id)
    finally:
        temp.unlink()
    return key_id, key


def _read_key(key_id: str) -> str:
    """A key that cannot be read (a folder, another mode, not UTF-8, empty) is as gone as a
    removed one."""
    try:
        key = (keys_dir() / key_id).read_text().strip()
    except (OSError, UnicodeDecodeError) as exc:
        raise Refused("unknown key") from exc
    if not key:
        raise Refused("unknown key")
    return key


def _mac(key: str, key_id: str, payload: str) -> str:
    message = f"{VERSION}|{key_id}|{payload}".encode()
    return _b64(hmac.new(key.encode(), message, hashlib.sha256).digest())


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> str:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4)).decode()
