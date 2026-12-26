// A classic Blob worker supports file:// in Chromium. Load ES modules via dynamic import.
function decode(text) {
  if (Uint8Array.fromBase64) return Uint8Array.fromBase64(text);
  const raw = atob(text);
  const bytes = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
  return bytes;
}

async function inflate(text) {
  const stream = new Blob([decode(text)]).stream().pipeThrough(new DecompressionStream("gzip"));
  return new Uint8Array(await new Response(stream).arrayBuffer());
}

async function moduleFrom(bytes) {
  const url = URL.createObjectURL(new Blob([bytes], { type: "text/javascript" }));
  try {
    return await import(url);
  } finally {
    URL.revokeObjectURL(url);
  }
}

async function bootstrap(assets) {
  const files = new Map(
    await Promise.all(Object.entries(assets).map(async ([name, data]) => [name, await inflate(data)])),
  );
  self.fetch = async (req) => {
    const url = new URL(req.url || String(req), "https://local.invalid/");
    const key = decodeURIComponent(url.pathname.split("/").pop());
    if (url.origin !== "https://local.invalid" || !files.has(key)) {
      throw Error("Offline resource unavailable: " + key);
    }
    const type = key.endsWith(".wasm") ? "application/wasm" : "application/octet-stream";
    return new Response(files.get(key), { headers: { "Content-Type": type } });
  };
  const [runtime, asm] = await Promise.all(
    ["pyodide.mjs", "pyodide.asm.mjs"].map((name) => moduleFrom(files.get(name))),
  );
  const py = await runtime.loadPyodide({
    indexURL: "https://local.invalid/",
    packageBaseUrl: "https://local.invalid/",
    createPyodideModule: asm.default,
    lockFileContents: new TextDecoder().decode(files.get("pyodide-lock.json")),
  });
  return { py, files };
}

async function install({ py, files }, packages) {
  const builtins = packages.filter((p) => p.builtin).map((p) => p.name);
  if (builtins.length) await py.loadPackage(builtins);
  for (const p of packages) {
    if (!p.builtin) py.unpackArchive(files.get(p.file), "zip", { extractDir: "/pkgs" });
  }
  files.clear();
  return py;
}

// Warm only the runtime. The next message supplies the command and the input.
let ready;
self.onmessage = async ({ data: job }) => {
  if (job.assets) {
    ready = bootstrap(job.assets).catch((error) => ({ error }));
    return;
  }
  try {
    const runtime = await ready;
    if (runtime.error) throw runtime.error;
    const py = await install(runtime, job.packages);
    const fs = py.FS;
    fs.mkdirTree("/src");
    fs.mkdirTree("/work");
    for (const [path, source] of Object.entries(job.sources)) {
      fs.writeFile("/src/" + path, decode(source));
    }
    for (const { path, bytes } of job.inputs) {
      if (path.split("/").some((p) => !p || p === "." || p === "..")) throw Error("Invalid input path");
      const file = "/work/" + path;
      fs.mkdirTree(file.substring(0, file.lastIndexOf("/")));
      fs.writeFile(file, bytes);
    }
    self.postMessage({ phase: "running" });
    py.globals.set("_payload", JSON.stringify(job.config));
    const result = JSON.parse(await py.runPythonAsync(job.runner + "\nexecute(_payload)"));
    if (result.error) {
      self.postMessage(result);
      return;
    }
    const files = result.files.map((name, i) => ({
      name,
      bytes: fs.readFile("/__results/" + i),
    }));
    const zip = files.length > 1 ? fs.readFile("/__results/all") : null;
    const transfer = files.map((f) => f.bytes.buffer);
    if (zip) transfer.push(zip.buffer);
    self.postMessage({ ...result, files, zip }, transfer);
  } catch (error) {
    self.postMessage({ error: String(error).slice(-4000) });
  }
};
