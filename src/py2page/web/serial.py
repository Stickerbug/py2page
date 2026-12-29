"""Explicit serial execution for independent, finite Python jobs inside Pyodide."""


def install_serial_threads(threads=True, pool_jobs=False):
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
            target = getattr(self, "_target", None)
            if (
                self.daemon
                and getattr(target, "__module__", "") == "jupyter_core.utils"
                and getattr(target, "__name__", "") == "_runner"
            ):
                raise RuntimeError(
                    "Jupyter background event loop cannot run serially. "
                    "For trusted Python notebooks with nbclient, use --notebook-kernel."
                )
            if self.daemon and not target:
                raise RuntimeError("Daemon services cannot run in serial mode")
            # daemon only controls shutdown in CPython. In serial mode a
            # finite daemon job also completes before start() returns. A real
            # background service still requires the worker timeout or Stop.
            self.invoked = self.active = True
            self._ident = threading.get_ident()
            self._started.set()
            # current_thread() must return the job, including any attributes
            # set by the library before start(). Restore nested jobs in LIFO
            # order. Only the worker's single physical thread exists here.
            previous = threading._active[self._ident]
            threading._active[self._ident] = self
            try:
                self.run()
            finally:
                threading._active[self._ident] = previous
                self.active = False

        def join(self, timeout=None):
            if not self.invoked or self.active:
                raise RuntimeError("Cannot wait for an unstarted or active serial job")

        def is_alive(self):
            return self.active

    # Preserve the standard executor type and class-level inspection used
    # by subclasses while routing all actual scheduling through submit.
    class SerialExecutor(concurrent.futures.ThreadPoolExecutor):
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

    if threads:
        threading.Thread = SerialThread
        concurrent.futures.ThreadPoolExecutor = SerialExecutor
        concurrent.futures.thread.ThreadPoolExecutor = SerialExecutor

    # The standard ThreadPool uses a SimpleQueue with a process semaphore even
    # though its tasks never leave this interpreter. Process pools require a
    # separate explicit opt-in, because serial workers share the same state.
    try:
        import multiprocessing.pool as pool
    except ImportError:
        return

    class Finished:
        def __init__(self, future):
            self.future = future

        def get(self, timeout=None):
            return self.future.result(timeout)

        def ready(self):
            return True

        def successful(self):
            return self.future.exception() is None

        def wait(self, timeout=None):
            pass

    class SerialPool:
        def __init__(self, processes=None, initializer=None, initargs=()):
            self.executor = SerialExecutor(processes, initializer=initializer, initargs=initargs)
            if initializer is not None:
                initializer(*initargs)
                self.executor.initializer = None

        def apply_async(self, func, args=(), kwds=None, callback=None, error_callback=None):
            future = self.executor.submit(func, *args, **(kwds or {}))
            error = future.exception()
            if error is not None:
                if error_callback is not None:
                    error_callback(error)
            elif callback is not None:
                callback(future.result())
            return Finished(future)

        def apply(self, func, args=(), kwds=None):
            return self.apply_async(func, args, kwds).get()

        def map_async(self, func, iterable, chunksize=None, callback=None, error_callback=None):
            return self.apply_async(
                lambda: list(map(func, iterable)), callback=callback, error_callback=error_callback
            )

        def starmap_async(self, func, iterable, chunksize=None, callback=None, error_callback=None):
            return self.map_async(
                lambda args: func(*args), iterable, chunksize, callback, error_callback
            )

        def map(self, func, iterable, chunksize=None):
            return self.map_async(func, iterable, chunksize).get()

        def starmap(self, func, iterable, chunksize=None):
            return self.starmap_async(func, iterable, chunksize).get()

        def imap(self, func, iterable, chunksize=1):
            if self.executor.closed or chunksize < 1:
                raise ValueError("Expected a running pool and a positive chunksize")
            return map(func, iterable)

        imap_unordered = imap

        def close(self):
            self.executor.shutdown()

        terminate = close

        def join(self):
            if not self.executor.closed:
                raise ValueError("Pool is still running")

        def __enter__(self):
            if self.executor.closed:
                raise ValueError("Pool not running")
            return self

        def __exit__(self, *args):
            self.terminate()

    if threads:
        pool.ThreadPool = SerialPool
    if pool_jobs:
        import multiprocessing as mp

        # Independent jobs share an interpreter. Do not emulate real processes,
        # shared memory, producer queues, timeouts or worker recycling.
        class Jobs(SerialPool):
            def __init__(
                self,
                processes=None,
                initializer=None,
                initargs=(),
                maxtasksperchild=None,
                context=None,
            ):
                if maxtasksperchild is not None or context is not None:
                    raise ValueError(
                        "Worker recycling and multiprocessing contexts require processes"
                    )
                super().__init__(processes, initializer, initargs)

        mp.Pool = pool.Pool = Jobs
        mp.Lock = threading.Lock
        mp.RLock = threading.RLock
