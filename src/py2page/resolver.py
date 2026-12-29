"""Bounded dependency search for a single browser. No package hooks or host markers."""

from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import date

from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name

from .packages import LIMIT, LegacyScripts, acquire, candidates, unavailable, validate_archive


@dataclass
class Edge:
    req: Requirement
    parent: str = ""
    locked: bool = False


class Conflict(ValueError):
    def __init__(self, message, name, edges):
        super().__init__(message)
        self.legacy = False
        self.causes = {name, *(e.parent for e in edges)}
        self.indirect = bool(edges) and all(e.parent and not e.locked for e in edges)


def browser_environment(python):
    return dict(
        python_version=".".join(python.split(".")[:2]),
        python_full_version=python,
        implementation_version=python,
        implementation_name="cpython",
        os_name="posix",
        sys_platform="emscripten",
        platform_system="Emscripten",
        platform_machine="wasm32",
        platform_release="",
        platform_version="",
        platform_python_implementation="CPython",
    )


class Resolver:
    def __init__(self, lock, hints, omitted, *, deps_as_of=None):
        if deps_as_of is not None:
            try:
                if date.fromisoformat(deps_as_of).isoformat() != deps_as_of:
                    raise ValueError
            except (TypeError, ValueError) as exc:
                raise ValueError("Use a UTC date like 2026-01-31 for --deps-as-of") from exc
        self.cutoff = deps_as_of
        self.index = lock["packages"]
        self.python = lock["info"]["python"]
        self.hints = hints or {}
        self.inferred = set()
        self.omitted = omitted
        self.env = browser_environment(self.python)
        self.meta = {}
        self.dependencies = {}
        self.parsed = {}
        self.retries = 0

    def edge(self, text, parent="", extras=(), locked=False):
        if text not in self.parsed:
            self.parsed[text] = Requirement(text)
        req = self.parsed[text]
        if req.url:
            raise ValueError("Only named package requirements from PyPI are supported")
        if not req.marker or any(
            req.marker.evaluate({**self.env, "extra": x}) for x in ("", *extras)
        ):
            return Edge(req, parent, locked)

    def children(self, wheel, extras):
        key = (wheel.sha256, frozenset(extras))
        if key in self.dependencies:
            return self.dependencies[key]
        name = wheel.name
        if wheel.sha256 not in self.meta:
            if wheel.builtin and wheel.filename.endswith(".zip"):
                with wheel.archive() as z:
                    validate_archive(z)
                self.meta[wheel.sha256] = None
            else:
                meta = wheel.metadata()
                if not SpecifierSet(meta.get("Requires-Python", "")).contains(self.python):
                    raise ValueError(
                        f"{name} requires Python {meta['Requires-Python']}, the runtime uses {self.python}"
                    )
                self.meta[wheel.sha256] = meta
        meta = self.meta[wheel.sha256]
        edges = []
        provided = set()
        if wheel.builtin:
            # loadPackage uses the pinned dependency list, including non-wheel shared libraries.
            edges.extend(
                self.edge(
                    child,
                    name,
                    locked=not self.index[canonicalize_name(child)]["file_name"].endswith(
                        "-none-any.whl"
                    ),
                )
                for child in self.index[name]["depends"]
            )
            provided = {canonicalize_name(e.req.name) for e in edges if e}
        if meta:
            offered = {canonicalize_name(x) for x in meta.get_all("Provides-Extra", [])}
            optional = (offered & self.hints.get(name, set())) - extras
            self.inferred.update(f"{name}[{extra}]" for extra in optional)
            extras = extras | optional
            for child in meta.get_all("Requires-Dist", []):
                # A Pyodide recipe can omit regular Python dependencies that
                # are still required by its shipped wheel. Keep loader pins
                # for dependencies it does supply, including shared libraries.
                edge = self.edge(child, name, extras)
                if edge and (
                    canonicalize_name(edge.req.name) not in provided
                    or edge.req.extras
                    or (extras and "extra" in child)
                ):
                    edges.append(edge)
        self.dependencies[key] = [edge for edge in edges if edge]
        return self.dependencies[key]

    def closure(self, selected):
        """Recompute reachable constraints so replacing a pin cannot leave stale children."""
        queue = deque(self.roots)
        needs = defaultdict(list)
        active = {}
        while queue:
            edge = queue.popleft()
            name = canonicalize_name(edge.req.name)
            needs[name].append(edge)
            # Verified single tasks may traverse optional frontends of the same suite.
            # The archive and combined byte ceilings still apply to every branch.
            limit = 96 if self.omitted is not None else 64
            if len(needs) > limit:
                raise ValueError(f"More than {limit} dependencies")
            wheel = selected.get(name)
            if not wheel:
                continue
            if name in active and edge.req.extras <= active[name]:
                continue
            extras = active.setdefault(name, set())
            extras.update(edge.req.extras)
            queue.extend(self.children(wheel, extras))
        for name, wheel in selected.items():
            if not wheel:
                continue
            edges = needs[name]
            unsatisfied = [
                e
                for e in edges
                if (e.locked and not wheel.builtin) or not e.req.specifier.contains(wheel.version)
            ]
            if unsatisfied:
                wants = ", ".join(sorted({str(e.req) for e in edges}))
                raise Conflict(
                    f"{wants} conflicts with {name}=={wheel.version}. Pin compatible versions with --with.",
                    name,
                    # Earlier, satisfied constraints are considered when the
                    # selected wheel itself runs out of candidates. Do not
                    # waste retries varying an unrelated sibling first.
                    unsatisfied,
                )
        return needs

    def solve(self, selected):
        needs = self.closure(selected)
        name = next((n for n in needs if n not in selected), None)
        if not name:
            return selected
        edges = needs[name]
        req = Requirement(name)
        for edge in edges:
            req.specifier &= edge.req.specifier
        direct = any(not e.parent for e in edges)
        locked = any(e.locked for e in edges)
        failure = None
        subset = self.omitted is not None and not direct and not locked
        for item in candidates(
            req,
            self.index,
            self.python,
            main=direct,
            locked=locked,
            optional_sources=subset,
            legacy_scripts=direct and not locked,
            as_of=None if direct or locked else self.cutoff,
        ):
            if isinstance(item, LegacyScripts) and self.omitted is None:
                error = Conflict(
                    unavailable(req, self.python) + " Only a Python 2 script wheel was published. "
                    "Try --task-only to check if it can be converted in the browser.",
                    name,
                    edges,
                )
                error.legacy = True
                raise error
            if failure:
                if self.retries >= 20:
                    break
                self.retries += 1
            wheel = acquire(name, item)
            if wheel is None:
                continue
            if sum(len(w.data) for w in selected.values() if w) + len(wheel.data) > LIMIT:
                raise ValueError("Combined packages exceed 96 MiB")
            try:
                return self.solve({**selected, name: wheel})
            except Conflict as exc:
                # Retry only a dependency on the path to the unsatisfied constraint.
                if name not in exc.causes:
                    raise
                if failure is None:
                    failure = exc
        if failure:
            failure.causes.update(e.parent for e in edges)
            raise failure
        if subset:
            return self.solve({**selected, name: None})
        message = unavailable(req, self.python)
        if not direct:
            if self.cutoff and not locked:
                message += f" PyPI dependency cutoff: {self.cutoff}."
            parents = sorted({e.parent for e in edges})
            message += " Required by " + ", ".join(parents) + "."
        raise Conflict(message, name, edges)

    def resolve(self, requirements, local=None, skipped_hints=None, pinned=()):
        self.roots = [edge for text in requirements if (edge := self.edge(text))]
        self.roots.extend(self.edge(name, locked=True) for name in sorted(pinned))
        try:
            result = self.solve(local or {})
        except Conflict:
            # Format guessing is only a convenience. It may not make a
            # previously resolvable tool impossible to package. Never catch
            # integrity failures, or drop an actual requirement from the user.
            if not self.inferred or skipped_hints is None:
                raise
            self.hints = {}
            self.dependencies.clear()
            self.retries = 0
            result = self.solve(local or {})
            skipped_hints.extend(sorted(self.inferred))
        if self.omitted is not None:
            self.omitted.extend(n for n, w in result.items() if w is None)
        return {n: w for n, w in result.items() if w is not None}
