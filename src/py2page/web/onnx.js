// Run the original ONNX graph using a single CPU backend in this worker.
// ort.wasm.bundle contains the JS loader. Supplying wasmBinary avoids a
// script URL, a network fallback, additional workers and external files.
async function prepareOrt(bytes) {
  const [ort, wasm] = await Promise.all([
    moduleFrom("ort.wasm.bundle.min.mjs", bytes),
    bytes("ort-wasm-simd-threaded.wasm"),
  ]);
  ort.env.wasm.numThreads = 1;
  ort.env.wasm.proxy = false;
  ort.env.wasm.wasmBinary = wasm;
  ort.env.logLevel = "error";
  const copy = (data) => {
    const buffer = data.getBuffer("u8");
    try {
      return new Uint8Array(buffer.data);
    } finally {
      buffer.release();
    }
  };
  const types = {
    int8: Int8Array,
    uint8: Uint8Array,
    int16: Int16Array,
    uint16: Uint16Array,
    int32: Int32Array,
    uint32: Uint32Array,
    int64: BigInt64Array,
    uint64: BigUint64Array,
    float32: Float32Array,
    float64: Float64Array,
    bool: Uint8Array,
  };
  return {
    async load(model) {
      const session = await ort.InferenceSession.create(copy(model), {
        executionProviders: ["wasm"],
      });
      return {
        inputs: JSON.stringify(session.inputMetadata),
        outputs: JSON.stringify(session.outputMetadata),
        close: () => session.release(),
        async infer(header, ...data) {
          const { names, inputs } = JSON.parse(header);
          const feeds = Object.create(null);
          for (const [i, { key, type, shape }] of inputs.entries()) {
            if (!Object.hasOwn(types, type))
              throw Error("Unsupported tensor type: " + type);
            const values = new types[type](copy(data[i]).buffer);
            feeds[key] = new ort.Tensor(type, values, shape);
          }
          const result = await session.run(feeds, names);
          return names.map((name) => {
            const tensor = result[name];
            if (!Object.hasOwn(types, tensor.type))
              throw Error("Unsupported output tensor: " + tensor.type);
            const { buffer, byteOffset, byteLength } = tensor.data;
            if (byteLength > 64 << 20)
              throw Error("Tensor exceeds the offline output limit");
            return [
              tensor.type,
              JSON.stringify(tensor.dims),
              new Uint8Array(buffer, byteOffset, byteLength),
            ];
          });
        },
      };
    },
  };
}
