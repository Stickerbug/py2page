"""Locate a WASI compiler without invoking a host cc, make or cmake."""

import os
import re
import shutil
from importlib import metadata
from pathlib import Path

from .csource import code
from .project import read_source

INSTALL_C = "Install the [c] extra for Zig or set WASI_SDK_PATH to the root of a WASI SDK."


def compiler(driver):
    """An explicit SDK takes priority. A broken setting should not silently switch tools."""
    suffix = ".exe" if os.name == "nt" else ""
    if sdk := os.environ.get("WASI_SDK_PATH"):
        name = "clang" if driver == "cc" else "clang++"
        return "wasi-sdk", shutil.which(str(Path(sdk).absolute() / "bin" / (name + suffix)))
    zig = shutil.which("zig")
    if not zig:
        try:
            dist = metadata.distribution("ziglang")
        except metadata.PackageNotFoundError:
            return "zig", None
        zig = shutil.which(str(dist.locate_file("ziglang/zig" + suffix)))
    return "zig", zig


def command(project, output):
    backend, executable = compiler(project.driver)
    if not executable:
        raise ValueError(INSTALL_C)
    args = [str(Path(executable).absolute())]
    if backend == "zig":
        args += [project.driver, "-target", project.target]
    else:
        args.append("-Wl,-z,stack-size=1048576")
    args += ["-Oz", "-Wl,--strip-all", f"-ffile-prefix-map={project.root}=."]
    if project.driver == "c++":
        args.append("-fno-exceptions")
    if any(re.search(r"\bclock\s*\(", code(read_source(p))) for p in project.sources):
        args += ["-D_WASI_EMULATED_PROCESS_CLOCKS", "-lwasi-emulated-process-clocks"]
    args.extend("-D" + d for d in project.defines)
    args.extend("-I" + str(p) for p in project.headers)
    args += ["-o", str(output)]
    for file in project.sources:
        if project.driver == "c++":
            args += ["-x", "c" if file.suffix == ".c" else "c++"]
        args.append(str(file))
    return args, os.environ.copy(), output
