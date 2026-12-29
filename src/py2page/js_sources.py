"""Stage adjacent sources without traversing an arbitrary working directory.

This is a prefilter for local builds. The JS linker makes the final decision
about which imports are real, including type-only and unreachable imports.
Only explicitly supplied --include JSON files become general runtime data.
"""

import re
from collections import deque
from pathlib import PurePosixPath

from . import npm
from .sample_tree import PRIVATE
from .wasi import read

# Restrict lookups to local literals. Never follow an absolute path or a URL,
# infer a package to download from a comment, or consult global node_modules.
REFERENCE = re.compile(
    r"""(?:\b(?:import|from)\s*|\b(?:import|require)\s*\(\s*|"""
    r"""(?:\b(?:fork|new\s+Worker)\s*\(\s*|\bspawn\s*\(\s*(?:process\.execPath|'node'|"node")\s*,\s*\[\s*)"""
    r"""(?:(?:new\s+URL|require\.resolve)\s*\(\s*)?)"""
    r"""(?P<quote>['"])(?P<path>\.{1,2}/[^'"\\:\x00-\x1f]{1,512})(?P=quote)"""
)
# A worker URL is often declared once and reused by multiple calls. The
# linker checks that an actual Worker constructor uses the binding.
WORKER_URL = re.compile(
    r"""\bnew\s+URL\s*\(\s*(?P<quote>['"])(?P<path>\.{1,2}/[^'"\\:\x00-\x1f]{1,512}\.[cm]?js)"""
    r"""(?P=quote)\s*,\s*import\.meta\.url\s*[,)]"""
)
EXTENSIONS = (".tsx", ".ts", ".jsx", ".js", ".json")
TS_ALIASES = {".js": (".ts", ".tsx"), ".jsx": (".tsx",), ".cjs": (".cts",), ".mjs": (".mts",)}
MANIFESTS = {"package.json", "package-lock.json", "tsconfig.json", "jsconfig.json"}


def resolve(source, relative):
    """Normalize a source-relative module name without touching the host."""
    parts = list(source.parent.parts)
    for part in PurePosixPath(relative).parts:
        if part == "..":
            if not parts:
                return
            parts.pop()
        elif PRIVATE.search(part) or len(part.encode("utf-8")) > 240:
            return
        else:
            parts.append(part)
    if not parts or len(parts) > 20 or parts[-1].lower() in MANIFESTS:
        return
    name = PurePosixPath(*parts)
    if name.suffix in npm.SOURCE | {".json"}:
        yield name
        for suffix in TS_ALIASES.get(name.suffix, ()):
            yield name.with_suffix(suffix)
    else:
        for suffix in EXTENSIONS:
            yield name.with_name(name.name + suffix)
        for suffix in EXTENSIONS:
            yield name / ("index" + suffix)


def stage_script(tree, script, includes):
    """Collect a bounded literal import graph rooted at a single JS or TS file."""
    queue = deque()
    staged = set()

    def add(name, path):
        if name in staged:
            raise ValueError(f"Duplicate JavaScript source name: {name}")
        if (
            name.suffix not in npm.SOURCE | {".json"}
            or name.name.lower() in MANIFESTS
            or any(PRIVATE.search(part) for part in name.parts)
        ):
            raise ValueError("Expected regular JS, TS or JSON source files")
        if len(staged) >= 1024:
            raise ValueError("Use a package.json project for more than 1,024 source files")
        source = read(path, 8)
        tree.put(tree.root / name, source)
        staged.add(name)
        if name.suffix != ".json":
            queue.append((name, source))

    for item in (script, *includes):
        add(PurePosixPath(item.name), item)
        if item.suffix == ".json":
            tree.resources.append(item.name)

    attempts = 0
    while queue:
        current, data = queue.popleft()
        source = data.decode("utf8", "replace")
        patterns = [REFERENCE]
        if "worker_threads" in source:
            patterns.append(WORKER_URL)
        for match in (m for pattern in patterns for m in pattern.finditer(source)):
            attempts += 1
            if attempts > 8192:
                raise ValueError("Use a package.json project for sources with many imports")
            for name in resolve(current, match["path"]):
                if name in staged:
                    break
                path = script.parent
                for part in name.parts:
                    path = path / part
                    if path.is_symlink():
                        break
                else:
                    if path.is_file():
                        add(name, path)
                        break
