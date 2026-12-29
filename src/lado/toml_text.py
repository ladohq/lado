"""A small TOML writer for the config files LADO writes (Codex's config.toml): the standard
library reads TOML, it does not write it."""

import math
import re


class Unwritable(ValueError):
    """A value LADO does not write as TOML (e.g. a date); `key` names it."""

    def __init__(self, key: str):
        super().__init__(f"cannot write {key} as TOML")
        self.key = key


BARE_KEY = re.compile(r"[A-Za-z0-9_-]+")
ESCAPES = {
    '"': '\\"',
    "\\": "\\\\",
    "\b": "\\b",
    "\t": "\\t",
    "\n": "\\n",
    "\f": "\\f",
    "\r": "\\r",
}


def toml_text(doc: dict) -> str:
    """`doc` as a TOML document; Unwritable for a value TOML or this writer cannot hold."""
    lines: list[str] = []
    _table(lines, [], doc)
    return "\n".join(lines) + "\n"


def _table(lines: list[str], path: list[str], table: dict) -> None:
    tables, arrays = [], []
    for key, value in table.items():
        if isinstance(value, dict):
            tables.append((key, value))
        elif _table_array(value):
            arrays.append((key, value))
        else:
            lines.append(f"{_key(key)} = {value_text(value, '.'.join([*path, key]))}")
    for key, value in tables:
        lines += ["", f"[{'.'.join(_key(k) for k in [*path, key])}]"]
        _table(lines, [*path, key], value)
    for key, items in arrays:
        for item in items:
            lines += ["", f"[[{'.'.join(_key(k) for k in [*path, key])}]]"]
            _table(lines, [*path, key], item)


def _table_array(value) -> bool:
    return isinstance(value, list) and bool(value) and all(isinstance(v, dict) for v in value)


def value_text(value, key: str) -> str:
    """`value`, the value of `key`, as TOML; Unwritable naming the key for one it cannot be."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if math.isnan(value):
            return "nan"
        if math.isinf(value):
            return "inf" if value > 0 else "-inf"
        return repr(value)
    if isinstance(value, str):
        return _string(value)
    if isinstance(value, list):
        return "[" + ", ".join(value_text(v, key) for v in value) + "]"
    if isinstance(value, dict):
        items = ", ".join(f"{_key(k)} = {value_text(v, f'{key}.{k}')}" for k, v in value.items())
        return "{ " + items + " }" if items else "{}"
    raise Unwritable(key)


def _key(key: str) -> str:
    return key if BARE_KEY.fullmatch(key) else _string(key)


def _string(text: str) -> str:
    out = []
    for char in text:
        if char in ESCAPES:
            out.append(ESCAPES[char])
        elif ord(char) < 0x20 or ord(char) == 0x7F:
            out.append(f"\\u{ord(char):04x}")
        else:
            out.append(char)
    return '"' + "".join(out) + '"'
