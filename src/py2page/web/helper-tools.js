// Explicitly selected WebAssembly helpers share the Python task's disposable
// worker. Each invocation gets a fresh VM and only a copy of /work.
const encodeText = new TextEncoder();
const maxOutput = 16 * 1024 * 1024;

function jqArguments(argv, inputs, stdin) {
  const flags = [];
  const args = argv.slice(1);
  let query;
  const decoder = new TextDecoder("utf-8", { fatal: true });
  while (args.length) {
    const value = args.shift();
    if (!value.startsWith("-") || value === "-") {
      query = value;
      break;
    }
    if (value === "--") {
      query = args.shift();
      break;
    }
    if (
      [
        "-f",
        "--from-file",
        "--slurpfile",
        "--rawfile",
        "--argfile",
        "-L",
        "--args",
        "--jsonargs",
      ].includes(value)
    )
      throw Error("Use a jq filter argument and one UTF-8 file or stdin.");
    flags.push(value);
    const count = ["--arg", "--argjson"].includes(value)
      ? 2
      : value === "--indent"
        ? 1
        : 0;
    if (args.length < count) throw Error("Missing jq operands for " + value);
    flags.push(...args.splice(0, count));
  }
  if (query == null || args.length > 1)
    throw Error("Use jq [options] FILTER [FILE].");
  if (args.length && args[0] !== "-") {
    const name = args[0].replace(/^(?:\.\/|\/work\/)/, "");
    const input = inputs.find((item) => item.path === name);
    if (!input) return { error: "No such input: " + name };
    stdin = input.bytes;
  }
  // Decode before invoking jq. Do not replace invalid bytes silently.
  return { query, flags, text: decoder.decode(stdin) };
}

async function runEmbeddedTool(tools, { entry, argv, stdin }, inputs) {
  const key = entry.target;
  if (!tools || !Object.hasOwn(tools.commands, key))
    throw Error("Helper not packaged: " + key);
  const { kind, data } = tools.commands[key];
  if (argv.some((s) => s.includes("\0")))
    throw Error("Invalid helper argument");
  const bytes = decode(stdin);
  if (kind === "wasi") {
    const [glue, wasm] = await Promise.all([
      moduleFrom("module", () => inflate(tools.shim)),
      inflate(data).then((blob) => WebAssembly.compile(blob)),
    ]);
    const result = await execute(
      { glue, wasm },
      argv,
      bytes,
      { asChild: true },
      inputs,
    );
    return {
      rc: result.rc,
      stdout: result.output,
      stderr: result.stderr,
      trace: "",
      files: result.files.map(({ name, bytes }) => ({ path: name, bytes })),
      removed: result.removedPaths,
    };
  }
  if (kind === "builtin" && key === "tesseract")
    return runOcr(tools.commands[key], argv, inputs, bytes);
  if (kind === "builtin" && key === "ruff")
    return runRuff(tools.commands[key], entry.options, inputs, bytes);
  if (kind !== "builtin" || key !== "jq")
    throw Error("Unsupported helper " + key);
  const args = jqArguments(argv, inputs, bytes);
  const result = args.error
    ? { exitCode: 2, stdout: "", stderr: "jq: " + args.error + "\n" }
    : await (
        await moduleFrom("module", () => inflate(data))
      ).raw(args.text, args.query, args.flags);
  const stdout = encodeText.encode(result.stdout),
    stderr = encodeText.encode(result.stderr);
  if (stdout.length + stderr.length > maxOutput)
    throw Error("Helper output exceeds 16 MiB");
  return {
    rc: result.exitCode,
    stdout,
    stderr,
    trace: "",
    files: [],
    removed: [],
  };
}
