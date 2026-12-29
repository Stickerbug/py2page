"""Compile reviewed local sources with fixed, shell-free toolchain invocations."""

import hashlib
import os
import shutil
import signal
import subprocess
import tempfile
from pathlib import Path

from . import ctoolchain
from .project import C_DRIVERS
from .wasm_interface import check_interface

LIMIT = 600
INSTALL = {
    "cc": ctoolchain.INSTALL_C,
    "c++": ctoolchain.INSTALL_C,
    "go": "Install Go 1.21+ and put its go command on PATH.",
    "rustc": "Install Rust and run rustup target add wasm32-wasip1.",
    "cargo": "Install Cargo and Rust, then run rustup target add wasm32-wasip1.",
}


def build_command(project, output, offline):
    """Build arguments are derived from the selected target, never the example argv."""
    root = project.root
    driver = project.driver
    if driver in C_DRIVERS:
        return ctoolchain.command(project, output)
    executable = shutil.which(driver)
    if not executable:
        raise ValueError(INSTALL[driver])
    args = [str(Path(executable).absolute())]
    env = os.environ.copy()
    if driver == "go":
        env.update(
            GOOS="wasip1",
            GOARCH="wasm",
            CGO_ENABLED="0",
            GOTOOLCHAIN="local",
            GOFLAGS="",
            GOENV="off",
            GOWORK="off",
        )
        if offline:
            env.update(GOPROXY="off", GOVCS="*:off")
        args += ["build", "-trimpath", "-buildvcs=false", "-ldflags=-s -w -buildid="]
        module = next((p for p in (root, *root.parents) if (p / "go.mod").is_file()), None)
        if module is None:
            env["GO111MODULE"] = "off"
        else:
            env["GO111MODULE"] = "on"
            if not (module / "vendor/modules.txt").is_file():
                args.append("-mod=readonly")
        args += ["-o", str(output), project.entry]
    elif driver == "rustc":
        args += [
            "--target",
            project.target,
            "--edition=2021",
            "-C",
            "opt-level=s",
            "-C",
            "strip=symbols",
            "--crate-name",
            "app",
            "--remap-path-prefix",
            f"{root}=.",
            "-o",
            str(output),
            project.entry,
        ]
    else:
        target = root / "target"
        env.update(CARGO_PROFILE_RELEASE_OPT_LEVEL="s", CARGO_PROFILE_RELEASE_STRIP="true")
        args += [
            "build",
            "--release",
            "--target",
            project.target,
            "--bin",
            project.binary,
            "--target-dir",
            str(target),
            "--manifest-path",
            project.entry,
        ]
        if (root / "Cargo.lock").is_file() or any(
            (p / "Cargo.lock").is_file() and (p / "Cargo.toml").is_file() for p in root.parents
        ):
            args.append("--locked")
        if offline:
            args.append("--offline")
        output = target / project.target / "release" / (project.binary + ".wasm")
    return args, env, output


def explain(driver, message):
    if driver in ("zig", "clang", "clang++"):
        if "file not found" in message or "undefined symbol" in message:
            return "Check --include sources and header directories, --define values and WASI library support."
        return "Check that the source only uses portable C/C++ and WASI Preview 1 APIs."
    if "wasm32-wasip1" in message and (
        "E0463" in message or "not be installed" in message or "target specification" in message
    ):
        return INSTALL[driver]
    if (
        "unsupported GOOS" in message
        or "Unknown option: build" in message
        or "flag provided but not defined: -buildvcs" in message
    ):
        return INSTALL[driver]
    if any(
        word in message for word in ("offline mode", "GOPROXY=off", "missing go.sum", "--locked")
    ):
        return "Check the lockfile and populate the dependency cache with the project's normal build tools."
    if any(
        word in message
        for word in (
            "syscall.",
            "build constraints exclude all Go files",
            "not supported on this target",
        )
    ):
        return "A dependency may require native OS APIs. Try a portable feature set or a different command."
    return "Check this project's WASI target support, dependencies and toolchain."


def run_compiler(args, env, root):
    # Capture diagnostics separately from JSON. Bound how much is read back
    # and terminate child compiler processes together on POSIX.
    with tempfile.TemporaryFile() as log:
        proc = subprocess.Popen(
            args,
            cwd=root,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            start_new_session=os.name == "posix",
        )
        try:
            rc = proc.wait(timeout=LIMIT)
        except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
            if os.name == "posix":
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            else:
                proc.kill()
            proc.wait()
            if isinstance(exc, KeyboardInterrupt):
                raise
            raise ValueError(f"Compilation exceeded {LIMIT} seconds") from exc
        if rc:
            log.seek(max(0, log.seek(0, 2) - 4096))
            message = log.read().decode("utf8", "replace").strip()
            driver = Path(args[0]).stem
            raise ValueError(f"{driver} build failed ({rc}). {explain(driver, message)}\n{message}")


def compile_project(project, *, trusted, offline):
    if project.driver == "cargo" and not trusted:
        raise ValueError(
            "Cargo may execute build scripts and procedural macros on this computer. "
            "For a reviewed project pass --trust-build, or supply a prebuilt --wasm file."
        )
    with tempfile.TemporaryDirectory(prefix="py2page-") as tmp:
        args, env, output = build_command(project, Path(tmp).resolve() / "app.wasm", offline)
        run_compiler(args, env, project.root)
        if output.is_symlink() or not output.is_file():
            raise ValueError("Expected a regular .wasm command from the compiler")
        if output.stat().st_size > 32 * 1024**2:
            raise ValueError(
                "Compiled module exceeds the 32 MiB limit. Reduce features or strip debug data."
            )
        blob = output.read_bytes()
    imports = check_interface(blob)
    return blob, imports


def source_app(config, mode, *, compile_now, trusted, preflight=None):
    """Plan and validate a source command, optionally materializing its WASI module."""
    from .engines import prepare_tool
    from .project import discover, inspect_sources

    cfg = dict(config)
    if {"wasm", "tool", "package"} & cfg.keys():
        raise ValueError("Choose a source project or --wasm, --tool or --package")
    path = cfg.pop("script")
    examples = cfg.get("examples", cfg.get("example"))
    hint = examples[0] if examples and isinstance(examples, list) else examples
    project = discover(
        path,
        cfg.pop("bin", None),
        hint,
        include=cfg.pop("include", ()),
        define=cfg.pop("define", ()),
    )
    output_slots = set()
    if project.driver in C_DRIVERS:
        from .csource import inspect_c

        options, warnings, output_slots = inspect_c(project)
    else:
        options, warnings = inspect_sources(project)
    offline = cfg.pop("offline_build", False)
    if not isinstance(offline, bool):
        raise ValueError("offline_build must be a boolean")
    cfg.setdefault("program", project.binary)
    if not isinstance(cfg["program"], str) or not cfg["program"]:
        raise ValueError("Choose a simple --program NAME")
    app = prepare_tool(cfg, mode, source_options=options, output_slots=output_slots)
    if preflight:
        preflight(app.spec)
    protected = [
        path,
        *project.sources,
        *cfg.get("sample", []),
        *(cfg[k] for k in ("help_file", "notice") if k in cfg),
    ]
    report = dict(
        language=project.language,
        driver=project.driver,
        binary=project.binary,
        entry=project.entry,
        target=project.target,
        compiled=False,
        on_path=bool(shutil.which(project.driver)),
        offline_build=offline,
        requires_trust=project.driver == "cargo",
        source_options=len(options),
    )
    if project.driver in C_DRIVERS:
        backend, executable = ctoolchain.compiler(project.driver)
        report.update(
            backend=backend,
            on_path=bool(executable),
            source_files=len(project.sources),
            definitions=len(project.defines),
            output_slots=sorted(output_slots),
        )
    if compile_now:
        blob, imports = compile_project(project, trusted=trusted, offline=offline)
        app.core["assets"]["wasm"] = blob
        app.spec["engine"]["sha256"] = hashlib.sha256(blob).hexdigest()
        if "timeout" not in cfg and len(blob) >= 12 * 1024**2:
            app.spec["timeout"] = 120
        report.update(compiled=True, module_bytes=len(blob), imports=imports)
    else:
        if not report["on_path"]:
            warnings.append(INSTALL[project.driver])
        if report["requires_trust"]:
            warnings.append(
                "Cargo builds may execute host code. Review dependencies and pass --trust-build to compile."
            )
    public = dict(app.spec, compiler=report, warnings=[*app.spec["warnings"], *warnings])
    return [app], protected, public
