"""Synchronous, finite Python child commands inside Pyodide. No host process API."""


def install_helpers(registry, launch, parent):
    import base64
    import errno
    import io
    import json
    import os
    import subprocess
    import sys
    from pathlib import Path

    commands = registry["commands"]
    tools = registry.get("tools", {})
    inherited = {k: parent[k] for k in ("publicEnv", "taskOnly", "serialThreads") if k in parent}
    folder = Path("/__bin")
    folder.mkdir()
    for name in (*commands, *tools):
        (folder / name).touch(mode=0o755)
    os.environ["PATH"] = str(folder)

    def resolve(argv):
        if not argv or any("\0" in value for value in argv):
            raise ValueError("Use a non-empty command without NUL bytes")
        name, *rest = argv
        if name in (sys.executable, "python", "python3"):
            if rest[:1] == ["-m"]:
                rest = rest[1:]
            elif rest and rest[0].startswith("-m"):
                rest[0] = rest[0][2:]
            else:
                raise ValueError("Use python -m with a packaged module")
            if rest and rest[0] in registry["modules"]:
                return rest, dict(kind="module", target=rest[0])
        else:
            key = name.removeprefix(str(folder) + "/")
            if key in commands:
                return argv, dict(kind="console", target=commands[key])
            if key in tools:
                return [key, *rest], dict(kind="helper", target=key)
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
            if (
                options
                or (env is not None and dict(env) != dict(os.environ))
                or (cwd is not None and Path(cwd).resolve() != Path("/work"))
                or Path.cwd() != Path("/work")
            ):
                raise ValueError(
                    "Child commands require the default workspace and environment"
                )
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
            paths = [str(p.relative_to("/work")) for p in globals()["snapshot"]()]
            request = dict(
                paths=paths,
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
