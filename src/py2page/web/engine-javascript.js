// The CLI and Node-compatible adapters are linked at build time. Input bytes
// are passed as values to a fresh worker, never interpolated into source code.
async function loadJavaScript(assets, cache) {
  const fresh = !(assets.module instanceof Blob);
  const [source, resources] = await Promise.all([
    fresh ? inflate(assets.module) : assets.module,
    assets.resources && inflate(assets.resources),
  ]);
  // One immutable copy shared by future workers. Only the boot code sends
  // this packet, before any guest module is evaluated or user file opened.
  const module = fresh
    ? new Blob([source], { type: "text/javascript" })
    : source;
  if (cache && fresh && module.size + (resources?.length || 0) <= 32 << 20) {
    const expanded = { module };
    if (resources) expanded.resources = new Blob([resources]);
    self.postMessage({ prepared: true, expanded });
  }
  const glue = await moduleFrom("module", () => module);
  return { glue, resources, module };
}

async function execute(
  { glue, resources, module },
  argv,
  stdin,
  entry,
  inputs,
) {
  if (inputs.length > workspaceCount) throw Error("Too many input files");
  let budget = workspaceBytes;
  const files = [];
  for (const { path, blob, bytes } of inputs) {
    checkName(path);
    if ((budget -= bytes?.byteLength ?? blob.size) < 0)
      throw Error("Inputs exceed 32 MiB");
    files.push({
      path,
      bytes: bytes || new Uint8Array(await blob.arrayBuffer()),
    });
  }
  const result = await glue.run(
    argv,
    stdin,
    files,
    entry.publicEnv,
    resources,
    module,
    null,
    entry.mergeStderr,
  );
  for (const file of result.files) checkName(file.name);
  return result;
}
