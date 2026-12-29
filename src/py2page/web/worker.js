// Only immutable resources may cross the boundary between runs. Only the first packet
// can populate the cache, before the entry point sees files or argv. Never share an instance, heap,
// Python globals or user-derived response with the next worker.
async function bootstrap({
  assets,
  packages,
  libraries = [],
  runner,
  compiled,
  cache,
  preload,
}) {
  const wasm = "pyodide.asm.wasm";
  const files = new Map();
  const firstLoad = cache && !(assets[wasm] instanceof Blob);
  const pending = Object.entries(assets).map(async ([name, asset]) => {
    if (asset instanceof Blob) return [name, asset];
    return [name, await inflate(asset)];
  });
  for (const [name, data] of await Promise.all(pending)) files.set(name, data);
  let wasmResponse;
  self.fetch = async (req) => {
    const url = new URL(req.url || String(req), "https://local.invalid/");
    const key = decodeURIComponent(url.pathname.split("/").pop());
    if (url.origin !== "https://local.invalid" || !files.has(key)) {
      throw Error("Offline resource unavailable: " + key);
    }
    const type = key.endsWith(".wasm")
      ? "application/wasm"
      : "application/octet-stream";
    const response = new Response(files.get(key), {
      headers: { "Content-Type": type },
    });
    if (key === wasm) wasmResponse = response;
    return response;
  };
  const bytes = async (name) => {
    const file = files.get(name);
    return file instanceof Blob
      ? new Uint8Array(await file.arrayBuffer())
      : file;
  };
  const [runtime, asm, lock] = await Promise.all([
    moduleFrom("pyodide.mjs", bytes),
    moduleFrom(
      files.has("pyodide.asm.js") ? "pyodide.asm.js" : "pyodide.asm.mjs",
      bytes,
    ),
    bytes("pyodide-lock.json"),
  ]);
  // Keep Pyodide's import setup, including its JS exception bridge. Intercept only
  // the tracked core response during bootstrap, never a package or user module.
  const streaming = WebAssembly.instantiateStreaming;
  if (cache && streaming) {
    WebAssembly.instantiateStreaming = async (source, imports) => {
      const response = await source;
      if (response === wasmResponse && compiled) {
        try {
          return {
            module: compiled,
            instance: await WebAssembly.instantiate(compiled, imports),
          };
        } catch {
          compiled = null;
        }
      }
      const result = await streaming(response, imports);
      if (response === wasmResponse) compiled = result.module;
      return result;
    };
  }
  // The resolver can replace a pure Python runtime dependency with a
  // compatible PyPI release. Don't make the loader request a second version.
  const manifest = JSON.parse(new TextDecoder().decode(lock));
  // A pure parent and an external plugin can own the same Python package.
  const managed = (p) => p.builtin && !p.coInstall;
  const unpacked = new Set(packages.filter(p=>!managed(p)).map((p)=>p.name));
  const normalized = (name) => name.toLowerCase().replace(/[-_.]+/g, "-");
  for (const item of Object.values(manifest.packages)) {
    item.depends = item.depends.filter(
      (name) => !unpacked.has(normalized(name)),
    );
  }
  // Pyodide 0.27 reads its lock by URL. Both loaders see the same offline manifest.
  const lockFileContents = JSON.stringify(manifest);
  if (files.has("pyodide.asm.js"))
    files.set("pyodide-lock.json", new TextEncoder().encode(lockFileContents));
  let py;
  try {
    py = await runtime.loadPyodide({
      indexURL: "https://local.invalid/",
      packageBaseUrl: "https://local.invalid/",
      createPyodideModule: asm.default,
      lockFileContents,
    });
  } finally {
    if (streaming) WebAssembly.instantiateStreaming = streaming;
    wasmResponse = null;
  }
  let expanded;
  if (firstLoad) {
    // Avoid retaining a second copy of a large wheel collection.
    let budget = 32 * 1024 * 1024;
    expanded = { ...assets };
    for (const [name, data] of files) {
      if (data.byteLength <= budget) {
        expanded[name] = new Blob([data]);
        budget -= data.byteLength;
      }
    }
  }
  const builtins = packages.filter(managed).map((p) => p.name);
  // These are ABI-matched side modules. Let the guest's own dynamic loader
  // initialize each one when its Python binding requests the exact soname.
  for (const {file, name} of libraries) {
    if (name === "onnxruntime-web") continue;
    if (/^(?:DejaVuSans(?:-Bold)?|DroidSansFallbackFull)\.ttf$/.test(file)) {
      py.FS.mkdirTree("/usr/share/fonts");
      py.FS.writeFile("/usr/share/fonts/" + file, await bytes(file));
      continue;
    }
    if (!/^lib[\w.-]+\.so(?:\.\d+)*$/.test(file))
      throw Error("Invalid shared library name");
    py.FS.mkdirTree("/usr/lib");
    py.FS.writeFile("/usr/lib/" + file, await bytes(file));
  }
  if (builtins.length) await py.loadPackage(builtins);
  for (const p of packages) {
    if (!managed(p))
      py.unpackArchive(await bytes(p.file), "zip", { extractDir: "/pkgs" });
  }
  const ort = libraries.find(p=> p.name === "onnxruntime-web");
  if (ort) {
    py.globals.set("_ort", await prepareOrt(bytes));
    py.globals.set("_ort_version", ort.version);
  }
  files.clear();
  await py.runPythonAsync(runner);
  const conversions = packages.flatMap((p) => p.convert2to3 || []);
  if (conversions.length) {
    py.globals.set("_conversions", JSON.stringify(conversions));
    py.runPython("convert_legacy_sources(_conversions)");
  }
  if (preload && typeof prepareMedia === "function") prepareMedia(py);
  try {
    self.postMessage({ prepared: true, expanded, compiled });
  } catch {
    // Some file origins disallow structured cloning of a compiled module.
    self.postMessage({ prepared: true, expanded });
  }
  const childRuntime =
    typeof createHelperRunner === "function"
      ? {
          assets: expanded || assets,
          libraries,
          packages,
          runner,
          compiled,
          cache: false,
          preload: false,
        }
      : null;
  return { py, childRuntime };
}

let ready, resume;
// A fatal Pyodide trap can reject an internal promise without ever settling
// runPythonAsync. Report it through the normal worker channel, including when
// the trap happens during speculative startup before the first job arrives.
self.addEventListener("unhandledrejection", (event) => {
  if (event.reason?.pyodide_fatal_error !== true) return;
  event.preventDefault();
  const error = String(event.reason).slice(-4000);
  ready = Promise.resolve({ error });
  self.postMessage({ error });
});
self.onmessage = async ({ data: job }) => {
  if (job.assets) {
    ready = bootstrap(job).catch((error) => ({ error }));
    resume?.();
    return;
  }
  try {
    if (job.media) {
      if (await stageMedia(job)) {
        const files = [];
        await processMedia(job, files);
        self.postMessage({ files, rc: 0, logs: "" });
        return;
      }
      if (!ready) {
        self.postMessage({ phase: "runtime" });
        await new Promise((resolve) => {
          resume = resolve;
        });
      }
    }
    const { py, error, childRuntime } = await ready;
    if (error) throw error;
    const fs = py.FS;
    fs.mkdirTree("/src");
    fs.mkdirTree("/work");
    function write(root, path, data) {
      if (
        /[\\:\x00-\x1f]/.test(path) ||
        path.split("/").some((p) => !p || p === "." || p === "..")
      )
        throw Error("Invalid input path");
      const file = root + "/" + path;
      fs.mkdirTree(file.substring(0, file.lastIndexOf("/")));
      fs.writeFile(file, data);
    }
    for (const [path, source] of Object.entries(job.sources))
      write("/src", path, decode(source));
    const paths = new Set();
    for (const { path, bytes, blob } of job.inputs) {
      if (paths.has(path)) throw Error("Duplicate input path: " + path);
      paths.add(path);
      const temporary = job.config.child && path.startsWith("/__job/");
      write(
        temporary ? "/__job" : "/work",
        temporary ? path.slice(7) : path,
        blob ? new Uint8Array(await blob.arrayBuffer()) : bytes,
      );
    }
    self.postMessage({ phase: "running" });
    if (job.helpers && childRuntime && !job.config.child) {
      py.globals.set(
        "_browser_child",
        createHelperRunner(
          childRuntime,
          job.sources,
          job.helperSource,
          fs,
          job.toolAssets,
        ),
      );
      job.config.helpers = job.helpers;
    }
    py.globals.set("_payload", JSON.stringify(job.config));
    const media = job.config.entry.kind === "media";
    const result = media
      ? await executeMedia(py, job)
      : JSON.parse(await py.runPythonAsync("execute(_payload)"));
    if (result.error) {
      self.postMessage(result);
      return;
    }
    if (job.config.child) return returnChildResult(result, fs);
    const files = result.files.map((name, i) => ({
      name,
      bytes: fs.readFile("/__results/" + i),
    }));
    if (media) await processMedia(job, files);
    const zip =
      result.archive || files.length > 1 ? fs.readFile("/__results/all") : null;
    const transfer = files.filter((f) => f.bytes).map((f) => f.bytes.buffer);
    if (zip) transfer.push(zip.buffer);
    self.postMessage({ ...result, files, zip }, transfer);
  } catch (error) {
    self.postMessage({ error: String(error).slice(-4000) });
  }
};
