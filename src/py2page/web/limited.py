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
