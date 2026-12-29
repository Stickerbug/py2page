"""Opt-in compatibility for bounded tasks in a disposable Python worker."""


def install_limited_apis():
    import builtins
    import errno
    import functools
    import importlib.machinery
    import importlib.util
    import io
    import os
    import sys
    import types

    def unsupported(name):
        def call(*args, **kwargs):
            raise OSError(errno.ENOSYS, f"{name} is unavailable in a browser worker")

        return call

    def unavailable_module(name, operations):
        if name in sys.modules:
            return
        module = types.ModuleType(name)
        module.__spec__ = importlib.machinery.ModuleSpec(name, loader=None)
        for op in operations:
            setattr(module, op, unsupported(f"{name}.{op}"))
        sys.modules[name] = module

    if importlib.util.find_spec("curses") is None:
        # A batch subcommand can still be useful without a terminal. Fail at
        # the first interactive call, including setupterm and initscr.
        unavailable_module("curses", ("initscr", "setupterm", "wrapper", "endwin"))
        sys.modules["curses"].error = type("error", (Exception,), {"__module__": "curses"})

    # Some command suites import all their backends before dispatch. A local
    # formatting/validation task may never select the POSIX or parallel path.
    # Never report a made-up user, process ID, TTY or shared memory region.
    # A worker cannot change identity. Report its actual uid/gid when
    # Emscripten supplies those but leaves the effective accessors out.
    if not hasattr(os, "geteuid") and hasattr(os, "getuid"):
        os.geteuid = os.getuid
    if not hasattr(os, "getegid") and hasattr(os, "getgid"):
        os.getegid = os.getgid
    if not hasattr(os, "openpty"):
        os.openpty = unsupported("os.openpty")
    if importlib.util.find_spec("grp") is None:
        unavailable_module("grp", ("getgrgid", "getgrnam", "getgrall"))
    if importlib.util.find_spec("pwd") is None:
        unavailable_module("pwd", ("getpwuid", "getpwnam", "getpwall"))
    if importlib.util.find_spec("venv") is None:
        unavailable_module("venv", ("create", "EnvBuilder", "main"))
    if importlib.util.find_spec("_posixshmem") is None:
        unavailable_module("multiprocessing.shared_memory", ("SharedMemory", "ShareableList"))

    # 'U' meant universal newline translation. It has been the text-mode
    # default since Python 3.0, and the redundant spelling was removed in 3.11.
    @functools.wraps(io.open)
    def open_file(file, mode="r", *args, **kwargs):
        return original(file, "r" if mode in ("U", "rU", "Ur") else mode, *args, **kwargs)

    original = io.open
    builtins.open = io.open = open_file

    # POSIX does not specify numeric errno values. A few Unix tools catch
    # OSError, then compare exc.errno with a literal 2. WASI uses ENOENT=44.
    # Translate only this comparison in imported guest modules. Never alter
    # errno, suppress missing-file errors or edit files on disk.
    if errno.ENOENT != 2:
        install_errno_compat(errno.ENOENT)

    # A non-interactive console has no redraw loop. Disable only Rich's
    # optional refresh thread; progress updates and final output still run.
    try:
        from rich.live import Live
    except ImportError:
        return
    start = Live.start

    @functools.wraps(start)
    def start_manually(self, *args, **kwargs):
        self.auto_refresh = False
        return start(self, *args, **kwargs)

    Live.start = start_manually


def portable_enoent(tree, code):
    """Translate only comparisons on the name bound by a file-error handler."""
    import ast

    changed = False
    for handler in ast.walk(tree):
        if not isinstance(handler, ast.ExceptHandler) or not handler.name:
            continue
        if getattr(handler.type, "id", "") not in {"IOError", "OSError", "FileNotFoundError"}:
            continue
        for stmt in handler.body:
            if not isinstance(stmt, ast.If):
                continue
            expr = stmt.test
            if not (
                isinstance(expr, ast.Compare)
                and len(expr.ops) == 1
                and isinstance(expr.ops[0], (ast.Eq, ast.NotEq))
                and isinstance(expr.left, ast.Attribute)
                and expr.left.attr == "errno"
                and getattr(expr.left.value, "id", "") == handler.name
                and isinstance(expr.comparators[0], ast.Constant)
                and expr.comparators[0].value == 2
            ):
                continue
            expr.comparators[0].value = code
            changed = True
    return changed


def install_errno_compat(code):
    import ast
    from importlib.machinery import SourceFileLoader

    original = SourceFileLoader.source_to_code

    def compile_guest(self, data, path, *, _optimize=-1):
        if (
            isinstance(path, str)
            and path.startswith(("/pkgs/", "/src/"))
            and isinstance(data, bytes)
            and len(data) <= 1 << 20
            and b".errno" in data
        ):
            tree = ast.parse(data, path)
            if portable_enoent(tree, code):
                data = tree
        return original(self, data, path, _optimize=_optimize)

    SourceFileLoader.source_to_code = compile_guest
