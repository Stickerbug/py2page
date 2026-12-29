"""Verified npm distributions, in preference order. One target ABI per command."""

from dataclasses import dataclass

from packaging.specifiers import SpecifierSet


@dataclass(frozen=True)
class Runtime:
    python: str
    version: str
    digest: str
    platform: str

    @property
    def names(self):
        asm = "pyodide.asm.js" if self.version.startswith("0.") else "pyodide.asm.mjs"
        return ("pyodide.mjs", asm, "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json")

    @property
    def cdn(self):
        return f"https://cdn.jsdelivr.net/pyodide/v{self.version}/full/"


RUNTIMES = {
    "3.14": Runtime(
        "3.14.2",
        "314.0.8",
        "9a52704e0ae5b07aaacb8e4fed9f1658e8024694a078695ea45ac79dee4cefcb",
        "pyemscripten_2026_0_wasm32",
    ),
    "3.13": Runtime(
        "3.13.2",
        "0.29.5",
        "6749b10ee515a1458ecea36d860c8ce2a48366e85b3f92d749ad1840e4aff181",
        "pyemscripten_2025_0_wasm32",
    ),
    "3.12": Runtime(
        "3.12.7",
        "0.27.8",
        "2595c4b6800f8fc21d1e9b5222b3b3458b479b5f55fd241fee9ec6be0ad7edae",
        "pyodide_2024_0_wasm32",
    ),
    "3.11": Runtime(
        "3.11.3",
        "0.25.1",
        "d301c5b18b888ec7ad2bf616fcdd14eb36f4c9f41c513f89fcfcc3455d447a63",
        "emscripten_3_1_46_wasm32",
    ),
}
DEFAULT = next(iter(RUNTIMES.values()))
PYODIDE = DEFAULT.version


def for_target(python):
    return RUNTIMES.get(".".join(python.split(".")[:2]), DEFAULT)


def choose(name, requested, requires, *, existing=None):
    if requested is not None and requested not in RUNTIMES:
        raise ValueError("Choose a browser Python version from " + ", ".join(RUNTIMES))
    if existing and requested and RUNTIMES[requested].python != existing:
        raise ValueError(
            f"All bundled tools must share one Python version. The first uses {existing}"
        )
    options = [RUNTIMES[requested]] if requested else list(RUNTIMES.values())
    targets = [existing] if existing else [opt.python for opt in options]
    allowed = SpecifierSet(requires)
    for python in targets:
        if allowed.contains(python):
            return for_target(python)
    raise ValueError(
        f"{name} requires Python {requires}. Available browser versions: {', '.join(targets)}"
    )
