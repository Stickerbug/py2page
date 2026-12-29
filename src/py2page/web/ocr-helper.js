// Bridge Tesseract's positional input and output base to the disposable
// Python filesystem. The parent validates all returned paths before writing.
async function runOcr(tool, argv, inputs, stdin) {
  const result = (stdout, logs = "", files = [], rc = 0) => ({
    rc,
    stdout,
    stderr: encodeText.encode(logs),
    trace: "",
    files,
    removed: [],
  });
  const empty = new Uint8Array();
  const normalized = (path) => path.replace(/^(?:\.\/|\/work\/)/, "");
  try {
    const [, src, base, ...args] = argv;
    if (argv.length === 2 && ["--version", "-v"].includes(src))
      return result(encodeText.encode("tesseract 5.1.0-284-g9c08\n"));
    if (argv.length === 2 && src === "--list-langs") {
      const names = Object.keys(tool.models)
        .map((key) => key.slice(5))
        .sort();
      return result(
        encodeText.encode(
          "List of available languages (" +
            names.length +
            "):\n" +
            names.join("\n") +
            "\n",
        ),
      );
    }
    if (!src || !base)
      throw Error("Use tesseract INPUT OUTPUT_BASE [-l LANG] [FORMAT].");
    const bytes = ["stdin", "-"].includes(src)
      ? stdin
      : inputs.find((f) => f.path === normalized(src))?.bytes;
    if (!bytes) throw Error("Image not found: " + src);
    const pipe = ["stdout", "-"].includes(base);
    if (!pipe) childPath(normalized(base) + ".txt");
    const [glue, wasm] = await Promise.all([
      moduleFrom("module", () => inflate(tool.data)),
      inflate(tool.wasm).then((bytes) => WebAssembly.compile(bytes)),
    ]);
    const { files, logs } = await recognizeImage(
      { glue, wasm, assets: tool.models },
      bytes,
      args,
    );
    if (pipe) {
      if (files.size !== 1)
        throw Error("Choose a single format for standard output.");
      return result(files.values().next().value, logs);
    }
    return result(
      empty,
      logs,
      Array.from(files, ([ext, bytes]) => ({
        path: normalized(base) + "." + ext,
        bytes,
      })),
    );
  } catch (error) {
    return result(empty, "tesseract: " + error.message + "\n", [], 1);
  }
}
