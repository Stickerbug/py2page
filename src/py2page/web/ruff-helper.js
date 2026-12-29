// One Ruff workspace per invocation. Return only file changes, and validate
// every source position before writing any of them back to the Python VFS.
const ruffModules = new WeakMap();
async function ruffModule(tool) {
  if (!ruffModules.has(tool))
    ruffModules.set(
      tool,
      (async () => {
        const [api, wasm] = await Promise.all([
          moduleFrom("ruff_wasm.js", () => inflate(tool.data)),
          inflate(tool.wasm).then((bytes) => WebAssembly.compile(bytes)),
        ]);
        await api.default({ module_or_path: wasm });
        return api;
      })(),
    );
  return ruffModules.get(tool);
}

// A diagnostic may touch multiple ranges. Apply one complete fix, then
// recompute diagnostics so overlapping import edits never share old offsets.
function ruffFix(text, edits) {
  const lines = text.split("\n");
  const starts = [0];
  for (const line of lines) starts.push(starts.at(-1) + line.length + 1);
  const index = (location) => {
    const { row, column } = location;
    if (
      !Number.isInteger(row) ||
      !Number.isInteger(column) ||
      row < 1 ||
      row > lines.length ||
      column < 1
    )
      throw Error("Invalid Ruff fix location");
    const points = Array.from(lines[row - 1]);
    if (column > points.length + 1) throw Error("Ruff edit past end of line");
    return starts[row - 1] + points.slice(0, column - 1).join("").length;
  };
  const changes = edits
    .map((e) => ({
      start: index(e.location),
      end: index(e.end_location),
      text: e.content ?? "",
    }))
    .sort((a, b) => b.start - a.start);
  let limit = text.length;
  for (const change of changes) {
    if (change.end < change.start || change.end > limit)
      throw Error("Overlapping Ruff edits");
    text = text.slice(0, change.start) + change.text + text.slice(change.end);
    limit = change.start;
  }
  return text;
}

async function runRuff(tool, options, inputs, stdin) {
  const reply = (rc = 0, text = "", err = "", files = []) => ({
    rc,
    stdout: encodeText.encode(text),
    stderr: encodeText.encode(err),
    trace: "",
    files,
    removed: [],
  });
  try {
    if (options.error) throw Error(options.error);
    if (options.command === "--version")
      return reply(0, "ruff " + tool.version + "\n");
    const api = await ruffModule(tool);
    const workspace = new api.Workspace(
      options.config,
      api.PositionEncoding.Utf32,
    );
    const decoder = new TextDecoder("utf-8", { fatal: true });
    let output = "",
      failed = false;
    const files = [];
    try {
      const targets = new Set();
      for (const name of options.paths) {
        if (!name.endsWith("/")) targets.add(name);
        else
          for (const { path } of inputs) {
            if (
              (name === "./" || path.startsWith(name)) &&
              path.endsWith(".py") &&
              !path
                .split("/")
                .some(
                  (p) =>
                    p.startsWith(".") ||
                    p === "__pycache__" ||
                    p === "node_modules",
                )
            )
              targets.add(path);
          }
      }
      for (const path of targets) {
        const bytes =
          path === "-"
            ? stdin
            : inputs.find((item) => item.path === path)?.bytes;
        if (!bytes || bytes.byteLength > 2 << 20)
          throw Error("Ruff needs UTF-8 files up to 2 MiB");
        const original = decoder.decode(bytes);
        let text = original;
        if (options.command === "format") {
          text = workspace.format(text);
          if (options.check && text !== original) {
            failed = true;
            if (!options.quiet) output += "Would reformat: " + path + "\n";
          }
        } else {
          let findings = workspace.check(text);
          if (options.fix) {
            for (let count = 0; ; count++) {
              const fix = findings.find((f) => f.fix?.edits?.length)?.fix;
              if (!fix) break;
              if (count >= 128) throw Error("Too many Ruff edits");
              const next = ruffFix(text, fix.edits);
              if (next === text) throw Error("Unresolved Ruff edit");
              text = next;
              findings = workspace.check(text);
            }
          }
          failed ||= findings.length > 0 && !options.exitZero;
          if (path !== "-" || !options.fix)
            for (const finding of findings) {
              const { row, column } = finding.start_location;
              output +=
                path +
                ":" +
                row +
                ":" +
                column +
                ": " +
                (finding.code || "syntax-error") +
                " " +
                finding.message +
                "\n";
            }
        }
        if (!options.check && (options.fix || options.command === "format")) {
          if (path === "-") output += text;
          else if (text !== original)
            files.push({ path, bytes: encodeText.encode(text) });
        }
        if (output.length > maxOutput)
          throw Error("Ruff output exceeds 16 MiB");
      }
      if (encodeText.encode(output).length > maxOutput)
        throw Error("Ruff output exceeds 16 MiB");
      return reply(failed ? 1 : 0, output, "", files);
    } finally {
      workspace.free();
    }
  } catch (error) {
    return reply(2, "", "error: " + (error?.message || String(error)) + "\n");
  }
}
