"""Where LADO_HOME is: the one rule, for lado.state and for what must not load it (the front
of `lado mcp`, lado.mcp_stdio). The standard library only."""

import os
from pathlib import Path


def path() -> Path:
    """LADO_HOME, not made when it is not there."""
    return Path(os.environ.get("LADO_HOME") or Path.home() / ".lado")
