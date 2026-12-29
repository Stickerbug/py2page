// Only the in-memory filesystem populated by node-runtime is visible to WASI.
// A native addon can use its published single-threaded WebAssembly fallback.
import { WASI as Preview1 } from "./node-wasi-engine.js";
import fs from "./fs.js";

// Node can decode a view on a shared WebAssembly.Memory directly. Web IDL
// does not accept that view even when no data crosses worker boundaries.
// Copy only the requested slice, and only in workers that load node:wasi.
const decode = TextDecoder.prototype.decode;
TextDecoder.prototype.decode = function (source, options) {
  if (ArrayBuffer.isView(source) && !(source.buffer instanceof ArrayBuffer))
    source = new Uint8Array(
      source.buffer,
      source.byteOffset,
      source.byteLength,
    ).slice();
  else if (
    Object.prototype.toString.call(source) === "[object SharedArrayBuffer]"
  )
    source = new Uint8Array(source).slice();
  return decode.call(this, source, options);
};

export class WASI extends Preview1 {
  constructor(options = {}) {
    super({
      ...options,
      fs,
      returnOnExit: options.returnOnExit ?? true,
      print: (line) => process.stdout.write(line + "\n"),
      printErr: (line) => process.stderr.write(line + "\n"),
    });
  }
}
