// Only an in-memory root is preopened. No environment or host handles.
async function execute({ glue, wasm }, argv, stdin, entry, inputs) {
  const { WASI, File, OpenFile, ConsoleStdout } = glue;
  let length = 0;
  const output = [],
    errors = [];
  // Captured output is redirected, not a terminal. The shim's default
  // character device makes isatty() enable headings, colors or prompts.
  // Report WASI FILETYPE_REGULAR_FILE while retaining write-only rights.
  class Redirected extends ConsoleStdout {
    fd_fdstat_get() {
      const result = super.fd_fdstat_get();
      result.fdstat.fs_filetype = 4;
      return result;
    }
    fd_filestat_get() {
      const result = super.fd_filestat_get();
      result.filestat.filetype = 4;
      return result;
    }
  }
  const sink = (parts) =>
    new Redirected((bytes) => {
      length += bytes.length;
      if (length > maxOutput) throw Error("Output exceeds 16 MiB");
      parts.push(bytes.slice());
    });
  const workspace = await createWorkspace(glue, inputs);
  const wasi = new WASI(
    argv,
    [],
    [
      new OpenFile(new File(entry?.asChild ? stdin : encodeText.encode(stdin))),
      sink(output),
      sink(errors),
      workspace.root,
    ],
    { debug: false },
  );
  // browser_wasi_shim 0.4.2 counts UTF-16 units here but args_get writes
  // UTF-8 bytes. Under-allocation corrupts guest memory on non-ASCII paths.
  const argvBytes = argv.reduce((n, s) => n + encodeText.encode(s).length + 1, 0);
  wasi.wasiImport.args_sizes_get = (argc, size) => {
    const view = new DataView(wasi.inst.exports.memory.buffer);
    view.setUint32(argc, argv.length, true);
    view.setUint32(size, argvBytes, true);
    return 0;
  };
  for (const entry of WebAssembly.Module.imports(wasm)) {
    if (
      entry.module !== "wasi_snapshot_preview1" ||
      entry.kind !== "function" ||
      !Object.hasOwn(wasi.wasiImport, entry.name)
    ) {
      throw Error("Unsupported WASI import " + entry.module + "." + entry.name);
    }
  }
  const names = new Map(WebAssembly.Module.exports(wasm).map((e) => [e.name, e.kind]));
  if (names.get("_start") !== "function" || names.get("memory") !== "memory") {
    throw Error("Use a WASI Preview 1 command exporting _start and memory");
  }
  const instance = await WebAssembly.instantiate(wasm, { wasi_snapshot_preview1: wasi.wasiImport });
  const rc = wasi.start(instance);
  return {
    ...changedFiles(workspace),
    output: new Uint8Array(await new Blob(output).arrayBuffer()),
    ...(entry?.asChild
      ? {
          stderr: new Uint8Array(await new Blob(errors).arrayBuffer()),
          removedPaths: [...workspace.before.keys()],
        }
      : { logs: await new Blob(errors).text() }),
    rc,
  };
}
