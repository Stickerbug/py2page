"""Synchronous, finite Python child commands inside Pyodide. No host process API."""


def install_helpers(registry, launch, parent):
    import base64
    import errno
    import io
    import json
    import os
    import subprocess
    import sys
    import tempfile
    from pathlib import Path

    commands = registry["commands"]
    tools = registry.get("tools", {})
    inherited = {
        k: parent[k]
        for k in ("publicEnv", "taskOnly", "serialThreads", "serialPool")
        if k in parent
    }
    folder = Path("/__bin")
    folder.mkdir()
    for name in (*commands, *tools):
        (folder / name).touch(mode=0o755)
    os.environ["PATH"] = str(folder)
    if os.environ.get("TMPDIR", "/tmp") == "/tmp":
        os.environ["TMPDIR"] = tempfile.tempdir = str(globals()["SCRATCH"])

    def resolve(argv):
        if not argv or any("\0" in value for value in argv):
            raise ValueError("Use a non-empty command without NUL bytes")
        name, *rest = argv
        if name in (sys.executable, "python", "python3"):
            if rest[:1] == ["-m"]:
                rest = rest[1:]
            elif rest and rest[0].startswith("-m"):
                rest[0] = rest[0][2:]
            elif rest and not rest[0].startswith("-"):
                # Only an absolute path in the original source or package tree
                # can launch. The fresh child reads its immutable copy, never
                # an executable uploaded in /work or written by a previous job.
                script = Path(rest[0])
                if (
                    script.is_absolute()
                    and script.suffix == ".py"
                    and script.resolve() == script
                    and script.is_file()
                    and (script.is_relative_to("/src") or script.is_relative_to("/pkgs"))
                ):
                    return rest, dict(kind="script", target=str(script))
                raise ValueError("Use a script embedded in the page, outside the workspace")
            else:
                raise ValueError("Use python -m or an embedded Python script")
            if rest and rest[0] in registry["modules"]:
                return rest, dict(kind="module", target=rest[0])
        else:
            key = name.removeprefix(str(folder) + "/")
            if key in commands:
                return argv, dict(kind="console", target=commands[key])
            if key in tools:
                kind = "git" if tools[key]["kind"] == "git" else "helper"
                entry = dict(kind=kind, target=key)
                if key == "ruff" and tools[key]["kind"] == "builtin":
                    entry["options"] = globals()["ruff_options"](rest)
                return [key, *rest], entry
        raise FileNotFoundError(errno.ENOENT, "Command not packaged for this browser", name)

    def output(target, data, fallback, text, encoding, errors):
        if target == subprocess.PIPE:
            buf = io.BytesIO(data)
            return io.TextIOWrapper(buf, encoding, errors) if text else buf
        if target != subprocess.DEVNULL and data:
            stream = fallback if target is None else target
            getattr(stream, "buffer", stream).write(data)
        return None

    class Process:
        """Popen subset for run, call, check_output and communicate. No background processes."""

        def __init__(
            self,
            args,
            bufsize=-1,
            *,
            stdin=None,
            stdout=None,
            stderr=None,
            shell=False,
            cwd=None,
            text=False,
            universal_newlines=False,
            encoding=None,
            errors=None,
            close_fds=True,
            startupinfo=None,
            env=None,
            **options,
        ):
            if shell:
                raise ValueError("Shell execution is unavailable in a browser")
            if isinstance(args, (str, bytes, os.PathLike)):
                args = [args]
            # Feature probes commonly pass a custom environment to an
            # optional executable. Report ENOENT before validating unsupported
            # launch settings. No command outside this registry can run.
            self.args = args
            self.argv, self.entry = resolve([os.fsdecode(s) for s in args])
            # Only this worker's runtime state is copied. Nothing comes from
            # the host environment, and nothing is persisted in the HTML.
            directory = Path(os.fsdecode(cwd) if cwd is not None else ".").resolve()
            if (
                startupinfo is not None
                or options
                or not (
                    directory.is_relative_to("/work")
                    or directory.is_relative_to(globals()["SCRATCH"])
                )
            ):
                raise ValueError("Use supported options and a child directory inside /work")
            if not directory.is_dir():
                raise FileNotFoundError(errno.ENOENT, "Child directory not found", str(directory))
            self.working_dir = str(directory)
            self.environment = None
            if self.entry["kind"] == "helper":
                if directory != Path("/work") or (
                    env is not None and dict(env) != dict(os.environ)
                ):
                    raise ValueError("WASM helpers require the default workspace and environment")
            else:
                values = os.environ if env is None else env
                if len(values) > 256:
                    raise ValueError("Too many child environment variables")
                environment = {os.fsdecode(k): os.fsdecode(v) for k, v in values.items()}
                if any(not k or "=" in k or "\0" in k or "\0" in v for k, v in environment.items()):
                    raise ValueError("Invalid child environment")
                if len(json.dumps(environment)) > 65536:
                    raise ValueError("Child environment exceeds 64 KiB")
                self.environment = environment
            self.returncode = None
            self._started = False
            self.text = text or universal_newlines or encoding or errors
            self.encoding = encoding or "utf-8"
            self.errors = errors or "strict"
            self.stdin = self.stdout = self.stderr = None
            self._out, self._err = stdout, stderr
            self._input = stdin
            if stdin == subprocess.PIPE:
                # A producer may write and close the pipe manually instead of
                # using communicate(). Run only after the complete input exists.
                class InputPipe(io.StringIO if self.text else io.BytesIO):
                    def write(pipe, value):
                        if self._started or self.returncode is not None:
                            raise BrokenPipeError("Child input has already been delivered")
                        if pipe.tell() + len(value) > 1024**2:
                            raise ValueError("Helper stdin exceeds 1 MiB")
                        return super().write(value)

                    def __del__(pipe):
                        # Only an explicit close may launch a job. A pipe held
                        # in a reference cycle can be finalized at any time.
                        super().close()

                    def close(pipe):
                        if not pipe.closed:
                            try:
                                if not self._started and self.returncode is None:
                                    self._execute(None)
                            finally:
                                super().close()

                self.stdin = InputPipe()
            else:
                # Without a producer, stdout is immediately readable via Popen.
                self._execute(None)

        def __enter__(self):
            return self

        def __exit__(self, kind, *_):
            if kind:
                self.kill()
            else:
                self.wait()
            for stream in (self.stdin, self.stdout, self.stderr):
                if stream is not None:
                    stream.close()

        def _execute(self, timeout):
            if timeout is not None:
                raise ValueError("Use the page timeout for child commands")
            if self.returncode is not None:
                return
            if self._started:
                raise RuntimeError("Child execution did not finish")
            self._started = True
            from pyodide.ffi import can_run_sync, run_sync

            if not can_run_sync():
                raise RuntimeError(
                    "Python helpers need WebAssembly JSPI. Open in recent Chrome or Edge."
                )
            if self.stdin is not None:
                data = self.stdin.getvalue()
            elif self._input in (None, subprocess.DEVNULL):
                data = b""
            else:
                data = self._input.read(1024**2 + 1)
            if isinstance(data, str):
                data = data.encode(self.encoding, self.errors)
            if len(data) > 1024**2:
                raise ValueError("Helper stdin exceeds 1 MiB")
            directories = set()
            # Image wrappers commonly pass a temporary PNG and output prefix.
            embedded = self.entry["kind"] == "helper"
            ocr = (
                embedded
                and self.entry["target"] == "tesseract"
                and tools["tesseract"]["kind"] == "builtin"
            )
            scan = "snapshot" if embedded and not ocr else "shared_snapshot"
            paths = [globals()["shared_path"](p) for p in globals()[scan](directories)]
            request = dict(
                paths=paths,
                directories=sorted(directories),
                directory=self.working_dir,
                environment=self.environment,
                entry={**inherited, **self.entry},
                argv=self.argv,
                stdin=base64.b64encode(data).decode("ascii"),
            )
            response = run_sync(launch(json.dumps(request)))
            self.returncode = response.code
            out = bytes(response.stdout.to_py())
            err = bytes(response.stderr.to_py()) + response.trace.encode()
            if self._err == subprocess.STDOUT:
                out += err
            else:
                self.stderr = output(
                    self._err, err, sys.stderr, self.text, self.encoding, self.errors
                )
            self.stdout = output(self._out, out, sys.stdout, self.text, self.encoding, self.errors)

        def communicate(self, input=None, timeout=None):
            if input is not None:
                if self.stdin is None:
                    raise ValueError("Use stdin=PIPE to send input")
                self.stdin.write(input)
            self._execute(timeout)
            return (
                self.stdout.read() if self.stdout is not None else None,
                self.stderr.read() if self.stderr is not None else None,
            )

        def wait(self, timeout=None):
            self._execute(timeout)
            return self.returncode

        def poll(self):
            return self.returncode

        def kill(self):
            if self.returncode is None:
                self.returncode = -9

        terminate = kill

        @classmethod
        def __class_getitem__(cls, _):
            return cls

    subprocess.Popen = Process
