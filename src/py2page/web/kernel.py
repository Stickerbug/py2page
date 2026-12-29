"""In-process nbclient transport for a single, disposable browser worker.

Keep nbclient's command, execution policy, notebook format and error handling.
IPython executes the actual cells. Hand off only the messages needed by the
non-interactive client. No background thread, external process or socket.
"""


def install_notebook_kernel():
    import asyncio
    import base64
    import datetime
    import io
    import os
    import sys
    import traceback
    from contextlib import asynccontextmanager, chdir, redirect_stderr, redirect_stdout

    from pyodide.ffi import can_run_sync, run_sync

    if not can_run_sync():
        raise RuntimeError(
            "Notebook execution needs a browser with WebAssembly JS Promise Integration"
        )

    from IPython.core.interactiveshell import InteractiveShell
    from nbclient import NotebookClient
    from traitlets.config import Config

    class Channel:
        def __init__(self):
            self.messages = asyncio.Queue()

        async def get_msg(self, timeout=None):
            if timeout is None:
                return await self.messages.get()
            return await asyncio.wait_for(self.messages.get(), timeout)

        def post(self, parent, kind, **content):
            self.messages.put_nowait(
                dict(
                    msg_type=kind,
                    header=dict(msg_type=kind, date=datetime.datetime.now(datetime.timezone.utc)),
                    parent_header=dict(msg_id=parent),
                    content=content,
                    metadata={},
                )
            )

    class Client:
        def __init__(self):
            config = Config()
            config.HistoryManager.enabled = False
            config.InteractiveShell.colors = "nocolor"
            self.shell = InteractiveShell.instance(config=config)
            self.shell_channel = Channel()
            self.iopub_channel = Channel()
            self.number = 0

        def is_alive(self):
            return True

        def kernel_info(self):
            self.shell_channel.post(
                "info",
                "kernel_info_reply",
                language_info=dict(
                    name="python",
                    version=sys.version.split()[0],
                    file_extension=".py",
                    mimetype="text/x-python",
                    nbconvert_exporter="python",
                    pygments_lexer="ipython3",
                ),
            )
            return "info"

        async def execute(self, code, *, store_history=True, stop_on_error=True):
            self.number += 1
            parent = str(self.number)
            channel = self.iopub_channel
            count = self.number
            shell = self.shell
            budget = 16 << 20
            pending = io.StringIO()
            stream = ""

            def count_bytes(size):
                nonlocal budget
                budget -= size
                if budget < 0 or channel.messages.qsize() >= 4096:
                    raise ValueError("Notebook cell output is too large")

            def flush_stream():
                if pending.tell():
                    channel.post(parent, "stream", name=stream, text=pending.getvalue())
                    pending.seek(0)
                    pending.truncate(0)

            def post(kind, **content):
                flush_stream()
                count_bytes(len(str(content).encode("utf-8")))
                channel.post(parent, kind, **content)

            class Writer(io.TextIOBase):
                encoding = "utf-8"

                def __init__(self, name):
                    self.name = name

                def write(self, value):
                    nonlocal stream
                    count_bytes(len(value.encode("utf-8")))
                    if stream != self.name or pending.tell() >= 65536:
                        flush_stream()
                    stream = self.name
                    return pending.write(value)

                def flush(self):
                    flush_stream()

            def display(
                data, metadata=None, *, result=False, transient=None, update=False, **kwargs
            ):
                payload = {
                    key: base64.b64encode(value).decode() if isinstance(value, bytes) else value
                    for key, value in data.items()
                }
                extra = dict(execution_count=count) if result else {}
                if transient:
                    extra["transient"] = transient
                kind = (
                    "execute_result"
                    if result
                    else ("update_display_data" if update else "display_data")
                )
                post(kind, data=payload, metadata=metadata or {}, **extra)

            # IPython owns the compiler, namespace, display formatting and magics.
            # Send rich results without the interactive terminal's Out[n] prompt.
            shell.display_pub.publish = display
            shell.display_pub.clear_output = lambda wait=False: post("clear_output", wait=wait)
            hook = shell.displayhook
            hook.write_output_prompt = lambda: None
            hook.write_format_data = lambda data, md=None: display(data, md, result=True)

            def finish():
                hook._is_active = False

            hook.finish_displayhook = finish
            shell.showtraceback = lambda *args, **kwargs: None
            shell.showsyntaxerror = lambda *args, **kwargs: None
            post("status", execution_state="busy")
            post("execute_input", code=code, execution_count=count)
            with redirect_stdout(Writer("stdout")), redirect_stderr(Writer("stderr")):
                transformed = shell.transform_cell(code)
                result = await shell.run_cell_async(
                    code,
                    store_history=store_history,
                    transformed_cell=transformed,
                )
            error = result.error_before_exec or result.error_in_exec
            reply = dict(status="ok", execution_count=count)
            if error is not None:
                fields = dict(
                    ename=type(error).__name__,
                    evalue=str(error),
                    traceback=traceback.format_exception(error),
                )
                post("error", **fields)
                reply.update(status="error", **fields)
            post("status", execution_state="idle")
            self.shell_channel.post(parent, "execute_reply", **reply)
            return parent

    @asynccontextmanager
    async def session(client, **kwargs):
        info = client.nb.metadata.get("kernelspec", {})
        kernel = client.kernel_name or info.get("name", "python3")
        if (
            kernel not in {"python", "python3", "pyodide"}
            or info.get("language", "python").lower() != "python"
        ):
            raise ValueError("Only Python notebooks can run in this browser")
        if client.km is not None or client.extra_arguments:
            raise ValueError("External kernels and kernel arguments are unavailable")
        folder = (
            kwargs.get("cwd") or client.resources.get("metadata", {}).get("path") or os.getcwd()
        )
        with chdir(folder):
            client.kc = Client()
            try:
                yield
            finally:
                client.kc = None
                InteractiveShell.clear_instance()

    # Jupyter's default run_sync starts a thread if a loop is active. JSPI
    # suspends this worker while the Pyodide event loop drains instead.
    NotebookClient.async_setup_kernel = session
    NotebookClient.execute = lambda client, *a, **kw: run_sync(client.async_execute(*a, **kw))
