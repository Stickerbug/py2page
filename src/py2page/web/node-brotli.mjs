// One-shot Google Brotli in a private, memory-bounded Wasm instance.
// Streams buffer to the final chunk. No native add-on or fetch at run time.
const limit = 16 << 20;
const constants = {
  BROTLI_PARAM_MODE: 0,
  BROTLI_PARAM_QUALITY: 1,
  BROTLI_PARAM_LGWIN: 2,
  BROTLI_MODE_GENERIC: 0,
  BROTLI_MODE_TEXT: 1,
  BROTLI_MODE_FONT: 2,
  BROTLI_MIN_QUALITY: 0,
  BROTLI_MAX_QUALITY: 11,
  BROTLI_DEFAULT_QUALITY: 11,
  BROTLI_MIN_WINDOW_BITS: 10,
  BROTLI_MAX_WINDOW_BITS: 24,
  BROTLI_DEFAULT_MODE: 0,
  BROTLI_DEFAULT_WINDOW: 22,
};

function integer(value, min, max) {
  if (!Number.isInteger(value) || value < min || value > max)
    throw new RangeError("Invalid Brotli parameter");
  return value;
}

export function extend(api, binary, Transform) {
  let codec;
  function run(data, options, decode) {
    if (ArrayBuffer.isView(data))
      data = Buffer.from(data.buffer, data.byteOffset, data.byteLength);
    else if (typeof data === "string" || data instanceof ArrayBuffer)
      data = Buffer.from(data);
    else throw new TypeError("Expected a string, ArrayBuffer or byte view");
    if (data.byteLength > limit)
      throw new RangeError("Brotli input exceeds 16 MiB");
    const max = Math.min(
      limit,
      integer(options?.maxOutputLength ?? limit, 1, Number.MAX_SAFE_INTEGER),
    );
    const params = options?.params || {};
    if (
      options?.dictionary ||
      options?.info ||
      Object.keys(params).some((k) => decode || !["0", "1", "2"].includes(k))
    )
      throw new Error(
        "Only Brotli mode, quality and window size are supported",
      );
    const quality = integer(params[1] ?? 11, 0, 11);
    const window = integer(params[2] ?? 22, 10, 24);
    const mode = integer(params[0] ?? 0, 0, 2);
    if (!codec) {
      const mod = new WebAssembly.Module(binary());
      codec = new WebAssembly.Instance(mod, {
        wasi_snapshot_preview1: {
          proc_exit: (code) => {
            throw Error("Brotli stopped with status " + code);
          },
        },
      }).exports;
      codec._initialize();
    }
    const maxBytes = decode
      ? max
      : codec.BrotliEncoderMaxCompressedSize(data.length);
    const input = codec.malloc(Math.max(data.length, 1)),
      output = codec.malloc(maxBytes),
      size = codec.malloc(4);
    try {
      if (!input || !output || !size)
        throw new RangeError("Brotli memory limit exceeded");
      const heap = () => new DataView(codec.memory.buffer);
      new Uint8Array(codec.memory.buffer, input, data.length).set(data);
      heap().setUint32(size, maxBytes, true);
      const ok = decode
        ? codec.BrotliDecoderDecompress(data.length, input, size, output)
        : codec.BrotliEncoderCompress(
            quality,
            window,
            mode,
            data.length,
            input,
            size,
            output,
          );
      // C allocation may have replaced the ArrayBuffer during compression.
      const length = heap().getUint32(size, true);
      if (!ok || length > max || length > maxBytes)
        throw new Error("Invalid Brotli data or output exceeds limit");
      return Buffer.from(new Uint8Array(codec.memory.buffer, output, length));
    } finally {
      codec.free(size);
      codec.free(output);
      codec.free(input);
    }
  }
  function asyncCall(decode) {
    return (data, opts, done) => {
      if (typeof opts === "function") [done, opts] = [opts, undefined];
      if (typeof done !== "function")
        throw new TypeError("Expected a callback");
      queueMicrotask(() => {
        let result;
        try {
          result = run(data, opts, decode);
        } catch (e) {
          done(e);
          return;
        }
        done(null, result);
      });
    };
  }
  function stream(decode) {
    return class extends Transform {
      constructor(options = {}) {
        super(options);
        this.chunks = [];
        this.bytesWritten = 0;
        this.options = options;
      }
      _transform(chunk, encoding, callback) {
        const part = Buffer.from(chunk);
        this.bytesWritten += part.length;
        if (this.bytesWritten > limit) {
          callback(new RangeError("Brotli input exceeds 16 MiB"));
          return;
        }
        this.chunks.push(part);
        callback();
      }
      _flush(callback) {
        let data;
        try {
          data = run(Buffer.concat(this.chunks), this.options, decode);
        } catch (e) {
          callback(e);
          return;
        } finally {
          this.chunks = [];
        }
        callback(null, data);
      }
    };
  }
  const BrotliCompress = stream(false),
    BrotliDecompress = stream(true);
  return {
    ...api,
    constants: Object.freeze({ ...api.constants, ...constants }),
    BrotliCompress,
    BrotliDecompress,
    createBrotliCompress: (opts) => new BrotliCompress(opts),
    createBrotliDecompress: (opts) => new BrotliDecompress(opts),
    brotliCompressSync: (data, opts) => run(data, opts, false),
    brotliDecompressSync: (data, opts) => run(data, opts, true),
    brotliCompress: asyncCall(false),
    brotliDecompress: asyncCall(true),
  };
}
