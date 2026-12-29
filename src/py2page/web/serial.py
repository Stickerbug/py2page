"""Explicit serial execution for independent, finite Python jobs inside Pyodide."""


def install_serial_threads():
    import concurrent.futures
    import concurrent.futures.thread
    import threading

    class SerialThread(threading.Thread):
        """Run target on the calling thread. No scheduler or background I/O."""

        invoked = False
        active = False

        def start(self):
            if self.invoked:
                raise RuntimeError("Threads can only be started once")
            if self.daemon:
                raise RuntimeError("Background threads cannot run in serial mode")
            self.invoked = self.active = True
            self._ident = threading.get_ident()
            try:
                self.run()
            finally:
                self.active = False

        def join(self, timeout=None):
            if not self.invoked or self.active:
                raise RuntimeError("Cannot wait for an unstarted or active serial job")

        def is_alive(self):
            return self.active

    class SerialExecutor(concurrent.futures.Executor):
        def __init__(self, max_workers=None, thread_name_prefix="", initializer=None, initargs=()):
            if max_workers is not None and max_workers <= 0:
                raise ValueError("max_workers must be greater than 0")
            self.closed = False
            self.initializer = initializer
            self.initargs = initargs

        def submit(self, fn, /, *args, **kwargs):
            if self.closed:
                raise RuntimeError("Cannot schedule new futures after shutdown")
            if self.initializer is not None:
                self.initializer(*self.initargs)
                self.initializer = None
            future = concurrent.futures.Future()
            future.set_running_or_notify_cancel()
            try:
                future.set_result(fn(*args, **kwargs))
            except BaseException as exc:
                future.set_exception(exc)
            return future

        def shutdown(self, wait=True, *, cancel_futures=False):
            self.closed = True

    threading.Thread = SerialThread
    concurrent.futures.ThreadPoolExecutor = SerialExecutor
    concurrent.futures.thread.ThreadPoolExecutor = SerialExecutor
