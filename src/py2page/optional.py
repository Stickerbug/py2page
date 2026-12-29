"""Find an optional provider inside the selected releases, never via a guest command."""

import base64
import json
import re

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

from .resolver import browser_environment


def requirements(wheel):
    if wheel.builtin and wheel.filename.endswith(".zip"):
        return
    for text in wheel.metadata().get_all("Requires-Dist", []):
        req = Requirement(text)
        if not (req.url or req.extras):
            yield req


def missing_command(message):
    found = set()
    for a, b in re.findall(
        r"Command `([a-zA-Z0-9_][\w.-]{0,79})` not found\b"
        r"|The ([a-zA-Z0-9_][\w.-]{0,79}) command must be installed\b",
        message,
    ):
        found.add(canonicalize_name(a or b))
    if len(found) == 1:
        return found.pop()


def hinted_backend(message, samples):
    """Disambiguate an advertised backend list by a versioned data format.

    A marker such as {"format": "1.2"} can identify "format-validator".
    Never use an input key or a log message as the name of a new requirement.
    """
    offered = re.search(
        r"""\bNo [\w -]{0,48}backend available[.!]\s+Install one of (["'\w., -]{1,320})""",
        message,
        re.I,
    )
    if not offered or len(samples) != 1:
        return
    filename, payload = next(iter(samples.items()))
    if not filename.endswith(".json") or not isinstance(payload, str) or len(payload) > 1 << 20:
        return
    try:
        document = json.loads(base64.b64decode(payload, validate=True))
    except (RecursionError, ValueError):
        return
    if not isinstance(document, dict) or len(document) > 256:
        return
    formats = {
        canonicalize_name(k)
        for k, v in document.items()
        if re.fullmatch(r"[a-zA-Z]\w{1,47}", k)
        and isinstance(v, str)
        and re.fullmatch(r"\d{1,4}(?:\.\d{1,4}){1,3}", v)
    }
    candidates = {
        canonicalize_name(s) for s in re.findall(r"""["']([\w.-]{1,99})["']""", offered[1])
    }
    matches = {c for c in candidates if any(c.startswith(fmt + "-") for fmt in formats)}
    if len(matches) == 1:
        return matches.pop()


def declared_provider(message, root, wheels, python, extra, *, samples=None):
    """Use only named metadata from a previously verified archive.

    A CLI may select just one tool of a whole optional toolchain. Another
    common case is a portable task importing a Python adapter that its parent
    skipped under sys_platform != 'emscripten'. Check those exact declarations.
    A misspelt or arbitrary name in output is never a registry lookup.
    """
    command = missing_command(message) or hinted_backend(message, samples or {})
    module = re.search(r"""No module named ['"]([a-zA-Z]\w{0,99})['"]""", message)
    # Some commands catch ImportError and explicitly identify the same
    # optional module in their diagnostic. Only install a declared dependency,
    # never the whole test suite or a name taken from guest text.
    if not command and module:
        missing_name = canonicalize_name(module[1])
        suggestions = re.findall(
            r"""(?i)\bplease install\s+[\x60'"]([a-z][\w.-]{0,99})[\x60'"]""", message
        )
        if {canonicalize_name(s) for s in suggestions} == {missing_name}:
            command = missing_name
    requested = set(extra.split(",")) if extra else set()
    if not (command or module or requested):
        return
    env = browser_environment(python)
    providers = {}
    for req in requirements(root):
        name = canonicalize_name(req.name)
        if name in wheels or not req.marker:
            continue
        marker = str(req.marker)
        if name == command and re.fullmatch(r'extra == "[\w.-]+"', marker):
            # Extract just this one requirement, never a suite of dev tools.
            providers.setdefault(name, set()).add(str(req.specifier))
        elif name in requested and 'sys_platform != "emscripten"' in marker:
            if "extra" not in marker and req.marker.evaluate({**env, "sys_platform": "linux"}):
                providers.setdefault(name, set()).add(str(req.specifier))
    if module and not providers:
        # Some libraries conditionally drop their transport dependency but
        # the launcher imports that same module directly. Require an exact
        # version and only the one platform condition, never relax a range.
        missing = canonicalize_name(module[1])
        if missing in wheels:
            return
        for wheel in wheels.values():
            for req in requirements(wheel):
                if (
                    canonicalize_name(req.name) == missing
                    and str(req.marker) == 'sys_platform != "emscripten"'
                    and re.fullmatch(r"==[0-9][a-zA-Z0-9.+-]{0,63}", str(req.specifier))
                ):
                    providers.setdefault(canonicalize_name(req.name), set()).add(str(req.specifier))
    for name, versions in sorted(providers.items()):
        if len(versions) == 1:
            return name + next(iter(versions))
