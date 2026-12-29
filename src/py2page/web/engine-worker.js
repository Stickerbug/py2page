// One fresh worker per run. Cache only immutable modules, never a Go heap,
// a jq VM or a Ruff workspace containing the previous input.
const encodeText = new TextEncoder();
const maxOutput = 16 * 1024 * 1024;
let ready;
async function loadEngine({ assets, compiled, cache }) {
  if (typeof loadRenderer === "function") return loadRenderer(assets, cache);
  if (typeof loadJavaScript === "function")
    return loadJavaScript(assets, cache);
  const [glue, wasm, shim] = await Promise.all([
    assets.module && moduleFrom("module", (name) => inflate(assets[name])),
    compiled ||
      (assets.wasm &&
        inflate(assets.wasm).then((bytes) => WebAssembly.compile(bytes))),
    assets.shim && moduleFrom("shim", (name) => inflate(assets[name])),
  ]);
  if (cache && wasm && !compiled) {
    try {
      self.postMessage({ prepared: true, compiled: wasm });
    } catch {
      self.postMessage({ prepared: true });
    }
  }
  return { glue, wasm, shim, assets };
}
// A text engine accepts one stream. Bridge file operands by their positions,
// never by comparing a filename to arbitrary user-supplied option values.
function textStreams({ argv, stdin, streams = {}, entry }, inputs) {
  const { input, query, output } = streams;
  if (input == null && query == null) return { argv, stdin };
  const skip = new Set([input, output, query]);
  if (entry.pairedStreams) {
    for (const pos of [input, output])
      if (pos != null && !argv[pos].includes("=")) skip.add(pos + 1);
  }
  const args = argv.filter((_, i) => !skip.has(i));
  if (
    input != null &&
    (entry.pairedStreams ? inputs.length : argv[input] !== "-")
  ) {
    if (inputs.length !== 1 || inputs[0].bytes.length > 1024 * 1024)
      throw Error("Choose one UTF-8 file up to 1 MiB.");
    stdin = new TextDecoder("utf-8", { fatal: true }).decode(inputs[0].bytes);
    if (stdin.includes("\0"))
      throw Error("Choose UTF-8 text without NUL bytes.");
    if (entry.loader)
      args.push("--loader=" + entry.loader, "--sourcefile=" + argv[input]);
  }
  if (query != null) args.push(argv[query]);
  return { argv: args, stdin };
}
self.onmessage = async ({ data }) => {
  if (data.assets) {
    ready = loadEngine(data).catch((error) => ({ error }));
    return;
  }
  try {
    const engine = await ready;
    if (engine.error) throw engine.error;
    const { stdout, entry } = data.config;
    const { argv, stdin } = textStreams(data.config, data.inputs);
    if (encodeText.encode(stdin).length > 1024 * 1024)
      throw Error("Input exceeds 1 MiB");
    self.postMessage({ phase: "running" });
    const result = await execute(engine, argv, stdin, entry, data.inputs);
    if (result.files) return workspaceResult(result, stdout);
    const {
      text,
      output,
      logs = "",
      rc = 0,
      name,
      preview,
      tables,
      count,
    } = result;
    if (rc && !text && !output?.length && logs) throw Error(logs);
    const bytes = output ?? encodeText.encode(text);
    if (bytes.byteLength > maxOutput) throw Error("Output exceeds 16 MiB");
    self.postMessage(
      {
        files: [{ name: name || stdout, bytes, preview }],
        logs: logs.slice(0, 64000),
        rc,
        tables,
        count,
      },
      [bytes.buffer],
    );
  } catch (e) {
    self.postMessage({ error: String(e).slice(0, 4000) });
  }
};
