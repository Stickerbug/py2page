// Bundled as an ES module. All paths, streams and events belong to this run.
// No CLI code is imported until the virtual working directory has been filled.
import { begin, drain } from "./node-clock.mjs";
import fs from "./core/fs.js";
import { installGlob } from "./core/node-glob.mjs";
import path from "./core/path.js";
import crossPath from "./core/browser-path.cjs";
import buffer, { Buffer } from "./core/buffer.js";
import { EventEmitter } from "./core/events.js";
import stream, { Readable, Writable } from "./core/stream.js";
import util, { format } from "./core/util.js";
import url from "./core/url.js";
import os from "./core/os.js";
import resources from "command:resources";
import select, { registered } from "command:bins";

const limit = 16 << 20;
const root = "/work";
// Nominal Node API level for version gates. This worker implements a
// finite subset of the API, independent of the builder's installed Node.
const nodeVersion = "22.18.0";

function bufferEncodings() {
  const enc = (name) => typeof name === "string" && name.toLowerCase() === "base64url";
  const { isEncoding, from, byteLength } = Buffer;
  if (isEncoding("base64url")) return;
  Buffer.isEncoding = (name) => enc(name) || isEncoding(name);
  Buffer.from = (data, type, len) => from(data, enc(type) ? "base64" : type, len);
  Buffer.byteLength = (data, type) => byteLength(data, enc(type) ? "base64" : type);
  const string = Buffer.prototype.toString;
  Buffer.prototype.toString = function (type, ...args) {
    if (!enc(type)) return string.call(this, type, ...args);
    return string
      .call(this, "base64", ...args)
      .replaceAll("+", "-")
      .replaceAll("/", "_")
      .replace(/=+$/, "");
  };
}

// Each worker gets a fresh, in-memory module cache. The default build only
// accepts data. The CommonJS compiler below is eliminated unless the builder
// explicitly opts in to executable input with --js-codegen.
const libraries = new Map();
const moduleCache = Object.create(null);
const extensions = Object.create(null);
const pluginIndex = new Map();
const lazyBuiltins = new Map();
for (const [name, file, load] of registered) {
  const value = { file, load };
  pluginIndex.set(name, value);
  pluginIndex.set(file, value);
}

function createLocalRequire(base) {
  const dir = path.dirname(
    String(base).startsWith("file:") ? new URL(base).pathname : String(base),
  );
  const resolve = (name) => {
    if (load.builtin(name) !== undefined) return name;
    if (pluginIndex.has(name)) return pluginIndex.get(name).file;
    if (name.startsWith(".") || name.startsWith("/")) {
      const file = path.resolve(dir, name);
      if (file.startsWith(root + "/")) {
        for (const suffix of ["", ".json", ".js", ".cjs", "/index.js", "/index.json"]) {
          const input = file + suffix;
          if (!fs.existsSync(input) || !fs.statSync(input).isFile()) continue;
          if (input.endsWith(".json")) return input;
          if (!__WORKSPACE_CJS__)
            throw Error("Executable inputs require --js-codegen and trusted files");
          if (Object.hasOwn(extensions, path.extname(input))) return input;
          throw Error("Use a CommonJS .js or .cjs input or a registered extension");
        }
      }
    }
    if (name.endsWith(".json")) {
      if (name.startsWith(".") || name.startsWith("/")) {
        const file = path.resolve(dir, name);
        if (fs.existsSync(file)) return file;
      } else {
        for (let base = dir; base !== "/"; base = path.dirname(base)) {
          const file = path.resolve(base, "node_modules", name);
          if (fs.existsSync(file)) return file;
        }
      }
    }
    const error = Error("Module not found in bundle: " + name);
    error.code = "MODULE_NOT_FOUND";
    throw error;
  };
  const core = {
    fs,
    "fs/promises": fs.promises,
    os,
    url,
    path,
    stream: stream.Stream,
    buffer,
    events: EventEmitter,
    process: self.process,
    util,
    console,
  };
  const load = (name) => {
    const builtin = load.builtin(name);
    if (builtin !== undefined) return builtin;
    if (pluginIndex.has(name)) return pluginIndex.get(name).load();
    if (__WORKSPACE_CJS__ && libraries.has(name)) return libraries.get(name);
    const filename = resolve(name);
    if (__WORKSPACE_CJS__ && !filename.endsWith(".json") && !Object.hasOwn(moduleCache, filename)) {
      if (Object.keys(moduleCache).length >= 256) throw Error("Too many dynamic modules");
      if (!filename.startsWith(root + "/") || fs.statSync(filename).size > 2 << 20)
        throw Error("Use a CommonJS input in the workspace up to 2 MiB");
      const mod = {
        id: filename,
        filename,
        exports: {},
        loaded: false,
        path: path.dirname(filename),
        paths: self.modulePaths(path.dirname(filename)),
      };
      moduleCache[filename] = mod;
      try {
        mod.require = createLocalRequire(filename);
        mod._compile = (content, source) => {
          if (source !== filename || typeof content !== "string" || content.length > 4 << 20)
            throw Error("Invalid CommonJS compiler output");
          const code = content.replace(/^\uFEFF/, "").replace(/^#![^\n]*/, "");
          const execute = new Function(
            "exports",
            "require",
            "module",
            "__filename",
            "__dirname",
            code,
          );
          return execute.call(mod.exports, mod.exports, mod.require, mod, filename, mod.path);
        };
        extensions[path.extname(filename)](mod, filename);
        mod.loaded = true;
      } catch (error) {
        delete moduleCache[filename];
        throw error;
      }
    }
    if (!Object.hasOwn(moduleCache, filename)) {
      const value = JSON.parse(fs.readFileSync(filename, "utf8").replace(/^\uFEFF/, ""));
      moduleCache[filename] = { id: filename, filename, exports: value, loaded: true };
    }
    return moduleCache[filename].exports;
  };
  load.cache = moduleCache;
  load.extensions = extensions;
  load.builtin = (name) => {
    const id = name.replace(/^node:/, "");
    return Object.hasOwn(core, id) ? core[id] : lazyBuiltins.get(id)?.();
  };
  resolve.paths = (name) => {
    if (load.builtin(name) !== undefined) return null;
    if (/^\.{1,2}(?:\/|$)/.test(name)) return [dir];
    return self.modulePaths(dir);
  };
  load.resolve = resolve;
  load.modules = Object.freeze(
    Object.fromEntries(Object.keys(core).map((id) => [id, "/* browser module */"])),
  );
  return load;
}

// The pinned in-memory filesystem predates fs.rm. Never follow links
// during a recursive removal, even when a command wrote them itself.
function fileOperations() {
  // Both Node spellings refer to the same virtual implementation here.
  fs.realpathSync.native ??= fs.realpathSync;
  fs.realpath.native ??= fs.realpath;
  // Older memfs versions insist on Buffer. A view over the same bytes lets
  // callers use a Uint8Array, including non-zero byte offsets, as in Node.
  const open = fs.promises.open.bind(fs.promises);
  fs.promises.open = async (...args) => {
    const handle = await open(...args);
    const read = handle.read.bind(handle);
    handle.read = async (buffer, offset, length, position) => {
      if (!ArrayBuffer.isView(buffer) || Buffer.isBuffer(buffer))
        return read(buffer, offset, length, position);
      const target = Buffer.from(buffer.buffer, buffer.byteOffset, buffer.byteLength);
      const result = await read(
        target,
        offset ?? 0,
        length ?? target.length - (offset ?? 0),
        position ?? null,
      );
      return { bytesRead: result.bytesRead, buffer };
    };
    return handle;
  };
  function remove(file, { force = false, recursive = false } = {}, depth = 0) {
    if (depth > 64) throw Error("Directory nesting limit exceeded");
    const name = file instanceof URL ? url.fileURLToPath(file) : file;
    let stat;
    try {
      stat = fs.lstatSync(name);
    } catch (err) {
      if (force && err.code === "ENOENT") return;
      throw err;
    }
    if (!stat.isDirectory()) return fs.unlinkSync(name);
    if (!recursive)
      throw Object.assign(Error("Expected a file: " + name), { code: "ERR_FS_EISDIR" });
    for (const entry of fs.readdirSync(name)) {
      remove(path.join(name, entry), { force, recursive }, depth + 1);
    }
    fs.rmdirSync(name);
  }
  fs.rmSync = remove;
  fs.rm = (file, options, done) => {
    if (typeof options === "function") {
      done = options;
      options = {};
    }
    if (typeof done !== "function") throw TypeError("Expected a callback");
    queueMicrotask(() => {
      try {
        remove(file, options);
      } catch (err) {
        done(err);
        return;
      }
      done(null);
    });
  };
  fs.promises.rm = async (file, options) => remove(file, options);
}

function workspace(inputs) {
  const before = new Map();
  fs.mkdirSync(root, { recursive: true });
  for (const { path: name, bytes } of inputs) {
    const target = path.join(root, name);
    if (before.has(name)) throw Error("Duplicate input path: " + name);
    fs.mkdirSync(path.dirname(target), { recursive: true });
    fs.writeFileSync(target, Buffer.from(bytes));
    before.set(name, bytes);
  }
  return () => {
    let size = 0,
      visits = 0;
    const files = [];
    function walk(prefix = "", depth = 0) {
      if (depth > 32) throw Error("Directory nesting limit exceeded");
      for (const leaf of fs.readdirSync(root + "/" + prefix).sort()) {
        if (++visits > 8192) throw Error("Too many workspace entries");
        const name = prefix + leaf;
        const target = root + "/" + name;
        const stat = fs.lstatSync(target);
        if (stat.isDirectory()) {
          walk(name + "/", depth + 1);
        } else if (stat.isFile()) {
          if (stat.size > 32 << 20) throw Error("Workspace file exceeds 32 MiB");
          const data = fs.readFileSync(target);
          const previous = before.get(name);
          before.delete(name);
          if (previous && previous.length === data.length && data.equals(Buffer.from(previous)))
            continue;
          if ((size += data.length) > limit || files.length >= 1024)
            throw Error("Results exceed 16 MiB or 1,024 files");
          files.push({ name, bytes: new Uint8Array(data) });
        }
      }
    }
    if (fs.existsSync(root)) walk();
    return { files, removed: before.size };
  };
}

function sink(fd) {
  const chunks = [];
  let length = 0;
  const stream = new Writable({
    // Model a piped descriptor with one chunk of backpressure. A caller
    // waiting for drain must get a turn even for a short final write.
    highWaterMark: 1,
    write(chunk, encoding, done) {
      if ((length += chunk.length) > limit) throw Error("Console output exceeds 16 MiB");
      chunks.push(Buffer.from(chunk));
      done();
    },
  });
  stream.isTTY = false;
  stream.fd = fd;
  stream.bytes = () => Buffer.concat(chunks);
  return stream;
}

function streams(text) {
  const bytes = Buffer.from(text);
  const stdin = new Readable({
    read() {
      if (bytes.length) this.push(bytes);
      this.push(null);
    },
  });
  stdin.isTTY = false;
  stdin.fd = 0;
  const stdout = sink(1);
  const stderr = sink(2);
  fs.writeFileSync("/dev/stdin", bytes);
  const readFile = fs.readFileSync;
  fs.readFileSync = (file, options) => readFile(file === 0 ? "/dev/stdin" : file, options);
  const writeFile = fs.writeFileSync;
  fs.writeFileSync = (file, data, options) => {
    if (file !== 1 && file !== 2) return writeFile(file, data, options);
    const encoding = typeof options === "string" ? options : options?.encoding;
    (file === 1 ? stdout : stderr).write(data, encoding);
  };
  // Stream loggers often write directly to descriptors 1 and 2, bypassing
  // process.stdout. Preserve the same byte sequence and callback contract.
  const writeSync = fs.writeSync;
  fs.writeSync = (fd, data, ...args) => {
    if (fd !== 1 && fd !== 2) return writeSync(fd, data, ...args);
    let bytes;
    if (typeof data === "string")
      bytes = Buffer.from(data, typeof args[1] === "string" ? args[1] : "utf8");
    else {
      const offset = args[0]?.offset ?? args[0] ?? 0;
      const length = args[0]?.length ?? args[1] ?? data.byteLength - offset;
      if (
        !Number.isInteger(offset) ||
        !Number.isInteger(length) ||
        offset < 0 ||
        length < 0 ||
        offset + length > data.byteLength
      )
        throw RangeError("Invalid output byte range");
      bytes = Buffer.from(data.buffer, data.byteOffset + offset, length);
    }
    (fd === 1 ? stdout : stderr).write(bytes);
    return bytes.length;
  };
  const write = fs.write;
  fs.write = (fd, data, ...args) => {
    if (fd !== 1 && fd !== 2) return write(fd, data, ...args);
    const done = args.pop();
    if (typeof done !== "function") throw TypeError("Expected a write callback");
    let count;
    try {
      count = fs.writeSync(fd, data, ...args);
    } catch (error) {
      queueMicrotask(() => done(error, 0, data));
      return;
    }
    queueMicrotask(() => done(null, count, data));
  };
  const line =
    (out) =>
    (...args) =>
      out.write(format(...args) + "\n");
  const log = line(stdout),
    warn = line(stderr);
  Object.assign(console, { log, info: log, debug: log, warn, error: warn, dir: log });
  return { stdin, stdout, stderr };
}

export async function run(argv, input, inputs, publicEnv = {}, payload) {
  const [program, loadCommand] = select(argv[0]);
  const started = performance.now();
  const proc = new EventEmitter();
  self.process = proc;
  self.global = self;
  self.Buffer = Buffer;
  bufferEncodings();
  fileOperations();
  installGlob(fs, path, url);
  // Nominal POSIX signal numbers for libraries registering cleanup listeners.
  // The worker cannot send or receive operating-system signals.
  os.constants ??= {};
  os.constants.signals ??= Object.fromEntries(
    (
      "HUP INT QUIT ILL TRAP ABRT BUS FPE KILL USR1 SEGV USR2 PIPE ALRM TERM STKFLT " +
      "CHLD CONT STOP TSTP TTIN TTOU URG XCPU XFSZ VTALRM PROF WINCH IO PWR SYS"
    )
      .split(" ")
      .map((key, i) => ["SIG" + key, i + 1]),
  );
  // This filesystem uses POSIX paths. Like Node on POSIX, do not add any
  // Windows namespace prefix when a glob library normalizes a path.
  path.win32 ??= crossPath.win32;
  path.win32.posix = path.posix;
  path.toNamespacedPath ??= (value) => value;
  if (path.posix) path.posix.toNamespacedPath ??= path.toNamespacedPath;
  // Console consumers use this to determine display width and strip
  // formatting on non-TTY outputs. Handle CSI formatting and OSC links.
  util.stripVTControlCharacters ??= (text) =>
    text.replace(/(?:\x1b\[|\x9b)[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)/g, "");
  // Default streams are non-TTY. Preserve ANSI styling when a CLI
  // explicitly asks to format even for a redirected stream.
  util.formatWithOptions ??= (options, ...args) => {
    if (args.length === 1 && typeof args[0] !== "string") return util.inspect(args[0], options);
    return format(...args);
  };
  util.styleText ??= (styles, text, options) => {
    if (options?.validateStream !== false) return text;
    const colors = util.inspect.colors || {};
    for (const key of [styles].flat().reverse()) {
      const pair = colors[key];
      if (pair) text = "\x1b[" + pair[0] + "m" + text + "\x1b[" + pair[1] + "m";
    }
    return text;
  };
  util.parseArgs ??= (await import("./core/parseargs/index.js")).parseArgs;
  self.createLocalRequire = createLocalRequire;
  self.commandModuleMeta = (meta) => {
    meta.resolve = (request, parent = meta.url) => {
      const name = String(request);
      if (/^(?:\.\.?\/|\/|file:|node:)/.test(name)) return new URL(name, parent).href;
      const from = createLocalRequire(parent);
      if (from.builtin(name) !== undefined) return "node:" + name;
      try {
        return url.pathToFileURL(from.resolve(name)).href;
      } catch (e) {
        if (e.code === "MODULE_NOT_FOUND") e.code = "ERR_MODULE_NOT_FOUND";
        throw e;
      }
    };
    return meta;
  };
  self.modulePaths = (directory) => {
    const paths = [];
    for (let d = path.resolve(directory); d !== "/"; d = path.dirname(d))
      if (path.basename(d) !== "node_modules") paths.push(path.join(d, "node_modules"));
    return [...paths, "/node_modules"];
  };
  self.registerSources = (files) => {
    for (const [name, text] of files) {
      if (!path.resolve(name).startsWith("/app/")) throw Error("Invalid bundled source path");
      fs.mkdirSync(path.dirname(name), { recursive: true });
      fs.writeFileSync(name, text);
    }
  };
  if (__COMMAND_MANIFEST__) {
    fs.mkdirSync("/app", { recursive: true });
    fs.writeFileSync("/app/package.json", JSON.stringify(__COMMAND_MANIFEST__));
  }
  for (const [name, start, length] of resources) {
    if (!path.resolve(name).startsWith("/app/") || !payload || start + length > payload.length)
      throw Error("Invalid runtime resource");
    fs.mkdirSync(path.dirname(name), { recursive: true });
    fs.writeFileSync(name, Buffer.from(payload.buffer, payload.byteOffset + start, length));
  }
  let directory = root;
  const stop = new Error("process.exit");
  let terminate,
    fail,
    stopping = false,
    completed;
  const exited = new Promise((resolve, reject) => {
    terminate = resolve;
    fail = reject;
  });
  const hrtime = (origin = [0, 0]) => {
    const elapsed = (performance.now() - started) * 1e6 - origin[0] * 1e9 - origin[1];
    return [Math.floor(elapsed / 1e9), Math.floor(elapsed % 1e9)];
  };
  hrtime.bigint = () => BigInt(Math.floor((performance.now() - started) * 1e6));
  // No host metrics are available to workers. Report heap estimates only
  // when exposed by the browser, with zero indicating an unknown counter.
  const memoryUsage = () => ({
    rss: 0,
    heapTotal: performance.memory?.totalJSHeapSize || 0,
    heapUsed: performance.memory?.usedJSHeapSize || 0,
    external: 0,
    arrayBuffers: 0,
  });
  memoryUsage.rss = () => 0;
  Object.assign(proc, {
    platform: "linux",
    arch: "wasm32",
    pid: 1,
    ppid: 0,
    version: "v" + nodeVersion,
    versions: { node: nodeVersion },
    features: Object.freeze({ require_module: false, inspector: false, tls: false }),
    release: { name: "node" },
    title: argv[0],
    argv: ["/usr/bin/node", program, ...argv.slice(1)],
    argv0: "node",
    execPath: "/usr/bin/node",
    execArgv: [],
    env: { NO_COLOR: "1", HOME: "/home", TMPDIR: "/tmp", TERM: "dumb", ...publicEnv },
    cwd: () => directory,
    chdir(name) {
      const target = path.resolve(directory, name);
      if (!fs.statSync(target).isDirectory()) throw Error("Not a directory");
      directory = target;
    },
    getuid: () => 1000,
    getgid: () => 1000,
    umask: () => 0o022,
    nextTick: (fn, ...args) => queueMicrotask(() => fn(...args)),
    emitWarning: (err) => console.warn(String(err)),
    hrtime,
    memoryUsage,
    uptime: () => (performance.now() - started) / 1000,
    exitCode: 0,
    sourceMapsEnabled: false,
    setSourceMapsEnabled(enabled) {
      if (typeof enabled !== "boolean") throw TypeError("Expected a boolean");
      proc.sourceMapsEnabled = enabled;
    },
    exit: (code) => leave(code, true),
    reallyExit: (code) => leave(code, false),
  });
  function leave(code, notify) {
    if (!stopping) {
      if (code !== undefined) proc.exitCode = Number(code);
      // A CLI can catch any JS exception, even one used to unwind exit().
      // Freeze the first result synchronously, before a broad catch can
      // append a spurious diagnostic or replace the exit status.
      try {
        completed = snapshot(notify);
        terminate();
      } catch (error) {
        fail(error);
        throw error;
      }
    }
    throw stop;
  }
  self.registerCore = (name, load) => lazyBuiltins.set(name, load);
  self.require = createLocalRequire(program);
  self.__entryModule = { filename: program, path: path.dirname(program), require: self.require };
  if (__WORKSPACE_CJS__) {
    self.registerLibrary = (name, value) => libraries.set(name, value);
    // An opt-in transpiler can wrap the .js loader and supply its own source
    // transformation. Extension registration and module caches live for one run.
    extensions[".js"] = extensions[".cjs"] = (mod, filename) =>
      mod._compile(fs.readFileSync(filename, "utf8"), filename);
  }
  self.importWorkspace = async (spec) => {
    const s = String(spec);
    const local = s.startsWith("file:///") ? decodeURIComponent(new URL(s).pathname) : s;
    if (pluginIndex.has(local)) {
      const value = pluginIndex.get(local).load();
      return value?.__esModule ? value : { ...value, default: value };
    }
    if (/^(?:@[\w.-]+\/)?[\w.-]+$/.test(local))
      throw Object.assign(Error("Module not found in bundle: " + local), {
        code: "ERR_MODULE_NOT_FOUND",
      });
    if (self.__launchFile && local === self.__launchFile[0])
      return self.__trackEntry(self.__launchFile[1]());
    if (
      !__WORKSPACE_CJS__ ||
      !path.isAbsolute(local) ||
      !path.resolve(local).startsWith(root + "/")
    )
      throw Object.assign(Error("Dynamic imports require a workspace file"), {
        code: "ERR_MODULE_NOT_FOUND",
      });
    const value = self.require(local);
    return value?.__esModule ? value : { default: value };
  };
  proc.getBuiltinModule = self.require.builtin;
  proc.binding = (name) => {
    if (name === "natives") return self.require.modules;
    if (name === "util") return util.types;
    throw Error("Node binding unavailable in a browser: " + name);
  };
  for (const dir of ["/home", "/tmp"]) fs.mkdirSync(dir, { recursive: true });
  Object.assign(os, {
    homedir: () => "/home",
    tmpdir: () => "/tmp",
    arch: () => proc.arch,
    platform: () => proc.platform,
  });
  const finish = workspace(inputs);
  const { stdin, stdout, stderr } = streams(input);
  Object.assign(proc, { stdin, stdout, stderr, openStdin: () => stdin.resume() });
  self.addEventListener("error", (e) => {
    e.preventDefault();
    if (e.error !== stop) fail(e.error || Error(e.message));
  });
  self.addEventListener("unhandledrejection", (e) => {
    e.preventDefault();
    if (e.reason !== stop) fail(e.reason);
  });
  const promises = new Set();
  self.__trackEntry = (result) => {
    if (result instanceof Promise) {
      promises.add(result);
      result.then(() => promises.delete(result), fail);
    }
    return result;
  };
  async function settle() {
    do {
      if (promises.size) await Promise.all(promises);
      await drain();
    } while (promises.size);
  }
  const invoke = async () => {
    begin();
    await loadCommand();
    await settle();
    proc.emit("beforeExit", proc.exitCode);
    await settle();
  };
  function snapshot(notify = true) {
    stopping = true;
    try {
      if (notify) proc.emit("exit", proc.exitCode);
    } catch (error) {
      if (error !== stop) throw error;
    }
    const result = finish();
    const diagnostics = stderr.bytes();
    const output = new Uint8Array(stdout.bytes());
    if (!result.files.length && !output.length && diagnostics.length)
      result.files.push({ name: "diagnostics.txt", bytes: new Uint8Array(diagnostics) });
    return {
      ...result,
      rc: Number(proc.exitCode || 0),
      logs: diagnostics.toString("utf8", 0, 64000),
      output,
    };
  }
  try {
    await Promise.race([invoke(), exited]);
  } catch (error) {
    if (error !== stop) throw error;
  }
  return completed ?? snapshot();
}
