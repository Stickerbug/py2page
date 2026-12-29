"""Actionable, bounded diagnostics for the CLI and the public compatibility report."""

import re

# A synchronous thread retry would wait forever for an event loop in this job.
JUPYTER_RUNNER = (
    r"(?:jupyter_core/utils/|__runner_thread\.start\(\))[\s\S]{0,1800}can't start new thread"
    r"|Jupyter background event loop cannot run serially"
)

# Match observations, never suggest commands taken from an untrusted program's log.
# Specific failures precede generic ones such as a missing module or a usage banner.
_RULES = (
    (
        "private",
        r"Refusing (?:linked, hidden or private sample|a hidden or linked project path)",
        "Use a regular file with synthetic, shareable data. Inspect the sample directory "
        "for hidden files, credentials and links.",
    ),
    (
        "cache",
        r"Not in the build cache:",
        "Populate the build cache on a connected builder. The end user's offline page "
        "does not require this cache.",
    ),
    (
        "archive",
        r"Unsafe npm path|archive exceeds|Too many entries in npm archive|tarball expands beyond",
        "Check the published archive layout and unpacked size. Try a smaller distribution "
        "or a source entry with only the files it needs.",
    ),
    (
        "package",
        r"no compatible pure Python|without a build step|No public npm version satisfies"
        r"|requires a compatible wheel|conflicts with .+Pin compatible versions",
        "Check the package pin and its dependencies for the target runtime. "
        "Use a release with portable sources or a compatible WebAssembly build.",
    ),
    (
        "codegen",
        r"unsafe-eval|Evaluating a string as JavaScript|require --js-codegen",
        "The command evaluates JavaScript at runtime. Prefer a precompiled version. "
        "Only use --js-codegen with trusted programs and inputs.",
    ),
    (
        "binary",
        r"locateFile\(|ctypes\.util\.find_library|cannot load library|Cannot find native binding"
        r"|not supported on this platform|Could not load the .+ module using the .+ runtime"
        r"|wasm32[^\n]{0,100}\.node\b|Unable to resolve [@\w/.-]+-wasm32",
        "Look for a WebAssembly build or a portable implementation of the native dependency. "
        "Installing the desktop library on the builder will not add it to the page.",
    ),
    (
        "kernel",
        JUPYTER_RUNNER,
        "A background event loop cannot run as a serial job. To execute trusted Python "
        "notebooks with nbclient, build with --notebook-kernel. For conversion, turn off "
        "cell execution.",
    ),
    (
        "process",
        r"can't start new thread|does not support processes|Command not packaged"
        r"|No module named ['\"](?:grp|pwd|_posixshmem)['\"]|cannot import name ['\"]openpty",
        "Try a single-worker mode or an in-process API. Browser workers cannot start "
        "arbitrary host programs.",
    ),
    (
        "entry",
        r"Choose --bin|Unknown command .+Available commands|multiple entry points",
        "Use --bin to select an entry and start the example with its installed command name.",
    ),
    (
        "module",
        r"No module named|cannot import name|Cannot find (?:module|package)|install either"
        r"|Module not found in bundle|Dynamic require|Failed to resolve module"
        r"|Could not resolve [\x22']",
        "Check the missing import against the project's declared dependencies. "
        "Use --with for a reviewed package or --include for a local resource.",
    ),
    (
        "inputs",
        r"Invalid form defaults or missing input|FileNotFoundError:|ENOENT: no such file",
        "Check virtual filenames and sample paths. Use --sample for public input files, "
        "--stdin for piped text or --output-arg for a destination.",
    ),
    (
        "usage",
        r"unexpected extra argument|--ignore-stdin|unrecognized arguments:|(?:^|\n)usage:",
        "Check the command against this exact version and input mode. Pass arguments "
        "directly in the example, without shell pipes or redirection.",
    ),
    (
        "network",
        r"Page attempted an external request",
        "Use a local input or an offline command mode. Verification requires the page "
        "to finish without contacting a server.",
    ),
    (
        "timeout",
        r"Timeout(?:Error| [0-9]+ms)|timed out|time limit reached",
        "Check whether the program waits for interactive input. Test a smaller sample "
        "before increasing the execution timeout.",
    ),
    (
        "content",
        r"Expected file missing\. Received|No downloaded file matches all expectations",
        "Inspect the names and contents of the actual downloads. Verify the intended "
        "output format and input data before changing an assertion.",
    ),
    (
        "download",
        r"No downloadable result",
        "Check the command log and output directory. Use a task that writes a file "
        "or produces text on stdout or stderr.",
    ),
    (
        "exit",
        r"Expected exit -?\d+, got -?\d+",
        "Inspect the program's diagnostics. For tools that report findings with a nonzero "
        "status, specify the intended --exit-code and check the downloaded result.",
    ),
)


def classify(message):
    """Return a stable category and static hint, or None when the cause is unclear."""
    for code, pattern, hint in _RULES:
        if re.search(pattern, message, re.IGNORECASE):
            return {"code": code, "hint": hint}
