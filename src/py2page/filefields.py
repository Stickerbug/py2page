"""Shared argument bindings for browser file engines."""

import re
from pathlib import Path

from .analyze import safe_path


def guest_file(name):
    safe_path(name)
    if "/" in name or name.startswith((".", "-")) or re.search(r'[\x00-\x1f<>:*?"|%[\]]', name):
        raise ValueError("Use a simple example filename inside the app")
    return Path(name).suffix.lower().lstrip(".")


def literal(value):
    return dict(key=value, kind="literal", value=value)


def control(key, label, value, kind="text", **options):
    return dict(key=key, label=label, kind=kind, value=value, required=True, **options)


def number(flag, label, value, low, high, decimal=False, **options):
    if (
        not re.fullmatch(r"\d+(?:\.\d+)?" if decimal else r"-?\d+", value)
        or not low <= float(value) <= high
    ):
        raise ValueError(f"{flag} must be between {low} and {high}")
    return control(
        flag,
        label,
        value,
        "number",
        flag=flag,
        min=low,
        max=high,
        step="any" if decimal else 1,
        **options,
    )


def choice(flag, label, value, values):
    if value not in values:
        raise ValueError(f"Unsupported {flag} value. Choose from {', '.join(values)}")
    return control(flag, label, value, "select", flag=flag, choices=list(values))


def take(tokens, flag):
    if not tokens:
        raise ValueError(f"Missing a value for {flag}")
    return tokens.pop(0)
