"""Optional, worker-local facilities for tools built on jupyter_client."""


def install_notebook_types():
    """Permit offline exporters to import kernel type declarations.

    An actual transport, context or message must never appear to work. This is
    installed only when the resolver had to omit pyzmq in a task-only build.
    """
    import errno
    import importlib.machinery
    import importlib.util
    import sys
    import types

    if importlib.util.find_spec("zmq") is not None:
        return

    class NoSockets:
        def __init__(self, *args, **kwargs):
            raise OSError(errno.ENOSYS, "ZeroMQ sockets and external kernels are unavailable")

        @classmethod
        def instance(cls, *args, **kwargs):
            return cls(*args, **kwargs)

    class EmptyTracker:
        # jupyter_client.session.DONE has no outstanding message references.
        done = True

        def wait(self, timeout=None):
            return None

    class ZMQError(Exception):
        pass

    def namespace(name, **bindings):
        module = types.ModuleType(name)
        module.__spec__ = importlib.machinery.ModuleSpec(name, loader=None)
        vars(module).update(bindings)
        sys.modules[name] = module
        return module

    # pyzmq constants used as function defaults by jupyter_client.
    zmq = namespace(
        "zmq",
        Context=NoSockets,
        Socket=NoSockets,
        Message=NoSockets,
        MessageTracker=EmptyTracker,
        ZMQError=ZMQError,
        NOBLOCK=1,
        REQ=3,
        DEALER=5,
        SUB=2,
    )
    zmq.asyncio = namespace("zmq.asyncio", Context=NoSockets, Socket=NoSockets)
    zmq.eventloop = namespace("zmq.eventloop")
    zmq.eventloop.zmqstream = namespace("zmq.eventloop.zmqstream", ZMQStream=NoSockets)
