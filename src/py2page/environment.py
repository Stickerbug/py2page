"""Explicit, public command settings. Never expand the builder's shell environment."""

import re

NAME = re.compile(r"[A-Z][A-Z0-9_]{0,63}")
RESERVED = re.compile(
    r"PASSWORD|PASSWD|TOKEN|SECRET|COOKIE|CREDENTIAL|PRIVATE|AUTH|(?:^|_)KEY(?:_|$)|"
    r"^APIKEY|^PATH$|^HOME$|^PWD$|^PYTHON|^NODE_|^LD_|^DYLD_|^SHELL$|^TMPDIR$|PROXY"
)


def public_environment(values):
    if isinstance(values, list):
        assignments = {}
        for pair in values:
            if not isinstance(pair, str) or "=" not in pair:
                raise ValueError("Supply a literal --public-env NAME=VALUE, never a host variable")
            key, value = pair.split("=", 1)
            if key in assignments:
                raise ValueError("Repeated --public-env name")
            assignments[key] = value
        values = assignments
    if not isinstance(values, dict) or len(values) > 32:
        raise ValueError("Use a public_env table with up to 32 public settings")
    for key, value in values.items():
        if not isinstance(key, str) or not NAME.fullmatch(key) or RESERVED.search(key):
            raise ValueError(
                "Use uppercase public variable names. Never bundle credentials or runtime paths."
            )
        if not isinstance(value, str) or len(value) > 512 or any(ord(c) < 32 for c in value):
            raise ValueError("Public environment values must be short, single-line strings")
    return dict(values)
