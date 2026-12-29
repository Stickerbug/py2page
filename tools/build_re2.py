"""Build the upstream google-re2 binding with pinned RE2, Abseil and pybind11."""

import re

from side_module import extract

ENGINE = "re2-2026-12-08"
ABSL = "abseil-cpp-20250814.1"
PYBIND = "pybind11-3.0.1"
INPUTS = {
    ENGINE: (
        "https://codeload.github.com/google/re2/tar.gz/refs/tags/2026-12-08",
        "d1f900f69d85bf46f5c3245b447d19f1830cc0d965bc8a5554545489d5244e0e",
    ),
    ABSL: (
        "https://codeload.github.com/abseil/abseil-cpp/tar.gz/refs/tags/20250814.1",
        "1692f77d1739bacf3f94337188b78583cf09bab7e420d2dc6c5605a4f86785a1",
    ),
    PYBIND: (
        "https://pypi.org/project/pybind11/3.0.1/#files",
        "9c0f40056a016da59bab516efb523089139fcc6f2ba7e4930854c61efb932051",
    ),
}


def re2_sources(re2, absl):
    """Resolve the two pinned CMake lists as data, without running the build scripts."""
    cmake = (re2 / "CMakeLists.txt").read_text()
    root = cmake.split("set(RE2_SOURCES", 1)[1].split(")", 1)[0]
    sources = [re2 / path for path in re.findall(r"[\w/]+\.cc", root)]
    targets = {}
    for path in sorted((absl / "absl").rglob("CMakeLists.txt")):
        for item in re.findall(r"absl_cc_library\((.*?)\n\)", path.read_text(), re.S):
            key = re.search(r"\bNAME\s+(\w+)", item)
            if not key or "TESTONLY" in item:
                continue
            files = [path.parent / f for f in re.findall(r'"([\w/]+\.cc)"', item)]
            targets[key[1]] = files, re.findall(r"absl::(\w+)", item)
    active = set()
    pending = re.findall(
        r"^\s*absl_(\w+)", cmake.split("set(ABSL_DEPS", 1)[1].split(")", 1)[0], re.M
    )
    while pending:
        dep = pending.pop()
        if dep in active:
            continue
        active.add(dep)
        if dep not in targets:
            raise ValueError("Missing Abseil build target: " + dep)
        files, children = targets[dep]
        pending.extend(children)
        sources.extend(files)
    if len(set(sources)) != 146:
        raise ValueError("Unexpected RE2 dependency graph")
    return sorted(set(sources))


def extension(repository, root, compile_port):
    work = root.parent
    notices = [(root / "LICENSE").read_text()]
    for name, (url, digest) in INPUTS.items():
        extract(repository, work, name + ".tar.gz", digest)
        notices.extend([f"{name} · {url}\nSHA-256 {digest}", (work / name / "LICENSE").read_text()])
    files = [root / "_re2.cc", *re2_sources(work / ENGINE, work / ABSL)]
    # A Pyodide side module lacks Emscripten's JavaScript stack tracer
    # and private console bindings. Use Abseil's standalone and POSIX paths.
    for file in ("base/internal/raw_logging.cc", "log/internal/globals.cc"):
        path = work / ABSL / "absl" / file
        source = path.read_text()
        marker = "#if defined(__EMSCRIPTEN__)\n  // In WebAssembly,"
        if source.count(marker) != 1:
            raise ValueError("Unexpected Abseil log routing")
        path.write_text(source.replace(marker, "#if 0\n  // In WebAssembly,"))
    notices.append(
        "2026-12-29: selected standalone stack handling and stderr logging in "
        "absl/base/internal/raw_logging.cc and absl/log/internal/globals.cc. "
        "Use libc's timezone symbol. See tools/build_re2.py."
    )
    flags = [
        "-I" + ENGINE,
        "-I" + ABSL,
        "-I" + PYBIND + "/include",
        "-D_timezone=timezone",
        "-DSTANDALONE_WASM",
    ]
    return {
        "re2/_re2.so": compile_port("_re2", files, flags),
        "re2/__init__.py": (root / "re2/__init__.py").read_bytes(),
    }, notices
