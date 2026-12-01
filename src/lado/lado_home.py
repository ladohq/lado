"""Where LADO_HOME is and how it is made: the one rule, for lado.state and for what must not
load it (the front of `lado mcp`, lado.mcp_stdio). The standard library only."""

import os
from pathlib import Path


def path() -> Path:
    """LADO_HOME, not made when it is not there."""
    return Path(os.environ.get("LADO_HOME") or Path.home() / ".lado")


def made() -> Path:
    """LADO_HOME, made when it is not there: closed to other users (700), whatever the
    umask; its parents as the umask makes them."""
    home = path()
    home.mkdir(mode=0o700, parents=True, exist_ok=True)  # the mode is the last part's
    return home
