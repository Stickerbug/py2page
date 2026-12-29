"""Small NumPy adapter for the ONNX Runtime Web CPU backend."""


def install_onnx(api, version):
    import importlib.machinery
    import json
    import os
    import sys
    from pathlib import Path
    from types import ModuleType, SimpleNamespace

    import numpy as np
    from pyodide.ffi import can_run_sync, run_sync

    provider = "CPUExecutionProvider"
    dtypes = {
        n: n
        for n in ("uint8", "int8", "uint16", "int16", "uint32", "int32", "uint64", "int64", "bool")
    }
    dtypes.update(float32="float", float64="double")

    def describe(metadata):
        entries = []
        for info in json.loads(metadata):
            dtype = info.get("type")
            if not info.get("isTensor") or dtype not in dtypes:
                raise NotImplementedError(f"Unsupported ONNX tensor type: {dtype}")
            entries.append(
                SimpleNamespace(
                    name=info["name"],
                    shape=info["shape"],
                    type=f"tensor({dtypes[dtype]})",
                )
            )
        return entries

    class InferenceSession:
        def __init__(self, path_or_bytes, sess_options=None, providers=None, provider_options=None):
            if (
                sess_options is not None
                or provider_options
                or providers not in (None, [provider], (provider,))
            ):
                raise NotImplementedError(
                    "Only the ONNX CPU provider with default options can run here"
                )
            if not can_run_sync():
                raise RuntimeError("ONNX inference requires WebAssembly JS Promise Integration")
            if isinstance(path_or_bytes, (str, os.PathLike)):
                path_or_bytes = Path(path_or_bytes).read_bytes()
            if not isinstance(path_or_bytes, (bytes, bytearray)) or len(path_or_bytes) > 64 << 20:
                raise ValueError("Supply a single ONNX model up to 64 MiB")
            self._session = run_sync(api.load(memoryview(path_or_bytes)))
            self._inputs = describe(self._session.inputs)
            self._outputs = describe(self._session.outputs)
            self._types = {
                entry["name"]: entry["type"] for entry in json.loads(self._session.inputs)
            }

        def get_inputs(self):
            return list(self._inputs)

        def get_outputs(self):
            return list(self._outputs)

        def get_providers(self):
            return [provider]

        def run(self, output_names, input_feed, run_options=None):
            if run_options is not None:
                raise NotImplementedError("RunOptions are unavailable in ONNX Runtime Web")
            available = [v.name for v in self._outputs]
            names = output_names or available
            if not isinstance(names, (list, tuple)) or not set(names) <= set(available):
                raise ValueError("Unknown ONNX output")
            if set(input_feed) != set(self._types):
                raise ValueError("Expected ONNX inputs: " + ", ".join(self._types))
            inputs, buffers = [], []
            size = 0
            for key, value in input_feed.items():
                dtype = np.dtype(self._types[key])
                if isinstance(value, np.ndarray) and value.dtype != dtype:
                    raise TypeError(f"{key} needs {dtype}, got {value.dtype}")
                a = np.asarray(value, dtype=dtype, order="C")
                size += a.nbytes
                if size > 64 << 20:
                    raise ValueError("ONNX inputs exceed 64 MiB")
                inputs.append(dict(key=key, type=dtype.name, shape=a.shape))
                buffers.append(memoryview(a).cast("B"))
            result = run_sync(
                self._session.infer(json.dumps(dict(names=names, inputs=inputs)), *buffers)
            )
            return [
                np.frombuffer(raw.to_py(), dtype=dtype).reshape(json.loads(shape)).copy()
                for dtype, shape, raw in result
            ]

        def close(self):
            if self._session is not None:
                run_sync(self._session.close())
                self._session = None

    module = ModuleType("onnxruntime")
    module.__spec__ = importlib.machinery.ModuleSpec(module.__name__, loader=None)
    module.__version__ = version
    module.InferenceSession = InferenceSession
    module.get_available_providers = lambda: [provider]
    module.disable_telemetry_events = lambda: None
    sys.modules[module.__name__] = module
