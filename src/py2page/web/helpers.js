// A synchronous Python call can await this promise through Pyodide's JSPI
// integration. Child workers can use the packaged code but never the host PATH.
const childBudget = 32 * 1024 * 1024;
function childPath(name) {
  const temporary = typeof name === "string" && name.startsWith("/__job/");
  if (temporary) name = name.slice(7);
  if (
    typeof name !== "string" ||
    name.length > 1024 ||
    /[\\:\x00-\x1f]/.test(name) ||
    name.split("/").some((part) => !part || part === "." || part === "..")
  )
    throw Error("Invalid helper path");
  return (temporary ? "/__job/" : "/work/") + name;
}
function readChildFiles(fs, names) {
  if (names.length > 1024) throw Error("Too many files for a child command");
  let remaining = childBudget;
  return names.map((path) => {
    const file = childPath(path);
    remaining -= fs.stat(file).size;
    if (remaining < 0) throw Error("Helper workspace exceeds 32 MiB");
    return { path, bytes: fs.readFile(file) };
  });
}
function returnChildResult(result, fs) {
  const stdout = fs.readFile("/__streams/stdout");
  const stderr = fs.readFile("/__streams/stderr");
  const files = readChildFiles(fs, result.files);
  const buffers = files.map((f) => f.bytes.buffer);
  self.postMessage({ complete: true, ...result, files, stdout, stderr }, [
    stdout.buffer,
    stderr.buffer,
    ...buffers,
  ]);
}

function createHelperRunner(runtime, sources, sourceBlob, fs, tools) {
  let calls = 0;
  return async (payload) => {
    if (++calls > 16) throw Error("Limit of 16 child commands reached");
    const { paths, ...config } = JSON.parse(payload);
    if (config.directories.length > 1024)
      throw Error("Too many helper directories");
    for (const name of config.directories) childPath(name);
    const inputs = readChildFiles(fs, paths);
    // A file: page and its worker have distinct opaque origins. The owner of
    // the child must create its own URL from the immutable, bundled script.
    let worker, url;
    const runPython = () => {
      url = URL.createObjectURL(sourceBlob);
      worker = new Worker(url);
      return new Promise((resolve, reject) => {
        worker.onerror = (e) =>
          reject(Error(e.message || "Child worker failed"));
        worker.onmessageerror = () =>
          reject(Error("Cannot read child worker response"));
        worker.onmessage = ({ data }) => {
          if (data.error) reject(Error(data.error));
          else if (data.complete) resolve(data);
        };
        try {
          worker.postMessage(runtime);
        } catch {
          worker.postMessage({ ...runtime, compiled: undefined });
        }
        worker.postMessage(
          { sources, inputs, config: { ...config, child: true } },
          inputs.map((item) => item.bytes.buffer),
        );
      });
    };
    try {
      const result =
        config.entry.kind === "helper"
          ? await runEmbeddedTool(tools, config, inputs)
          : await runPython();
      const known = new Set(paths);
      const dirs = new Set(config.directories);
      const { createdDirs = [], removedDirs = [] } = result;
      if (createdDirs.length > 1024 || removedDirs.length > 1024)
        throw Error("Too many helper directories");
      let remaining = childBudget;
      if (result.files.length > 1024 || result.removed.length > 1024)
        throw Error("Too many helper results");
      for (const file of result.files) {
        childPath(file.path);
        if (
          !(file.bytes instanceof Uint8Array) ||
          (remaining -= file.bytes.length) < 0
        )
          throw Error("Invalid or oversized helper output");
      }
      for (const name of result.removed) {
        if (!known.has(name)) throw Error("Unexpected deleted path");
        fs.unlink(childPath(name));
      }
      for (const name of removedDirs) {
        if (!dirs.has(name)) throw Error("Unexpected deleted directory");
        fs.rmdir(childPath(name));
      }
      for (const name of createdDirs) fs.mkdirTree(childPath(name));
      for (const file of result.files) {
        const path = childPath(file.path);
        fs.mkdirTree(path.slice(0, path.lastIndexOf("/")));
        fs.writeFile(path, file.bytes);
      }
      return {
        code: result.rc,
        stdout: result.stdout,
        stderr: result.stderr,
        trace: result.trace,
      };
    } finally {
      worker?.terminate();
      if (url) URL.revokeObjectURL(url);
    }
  };
}
