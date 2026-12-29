// Build-time only. Node executes this adapter and a pinned esbuild compiler.
// Application files are parsed as data and never required or imported here.
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const { isBuiltin } = require("node:module");
const esbuild = require("./compiler/lib/main.js");
const root = path.resolve("program");
const trusted = process.argv[3] === "codegen";
const usesLoader = trusted && process.argv[4] === "loader";
let library;
const core = path.resolve("core");
const commands = Object.entries(
  JSON.parse(fs.readFileSync("commands.json", "utf8")),
).map(([name, filename]) => [name, path.resolve(root, filename)]);
const children = [],
  lateModules = [];
const launchers = new Set(commands.map(([, file]) => file));
const runtime = path.resolve("node-runtime.mjs");
const clock = path.resolve("node-clock.mjs");
const readers = new Set();
const missingAtStartup = new Set();
const inDir = (file, dir) => file.startsWith(dir + path.sep);
const relative = (file) => path.relative(root, file).split(path.sep).join("/");
const virtualName = (file) => "/app/" + relative(file);
const notices = new Set();

// Dynamic import maps can cover a package's own test helpers. A missing
// development dependency is an error only if that branch is actually used.
// Never fetch or install a development dependency to satisfy this probe.
function devOnly(importer, name) {
  if (!inDir(importer, root) || !/^(?:@[\w.-]+\/)?[\w.-]+$/.test(name))
    return false;
  const parts = relative(importer).split("/");
  const i = parts.lastIndexOf("node_modules");
  if (i < 0 || !parts[i + 1]) return false;
  const folder = parts.slice(0, i + (parts[i + 1].startsWith("@") ? 3 : 2));
  const file = path.join(root, ...folder, "package.json");
  if (!fs.existsSync(file)) return false;
  const pkg = JSON.parse(fs.readFileSync(file, "utf-8"));
  return (
    Object.hasOwn(pkg.devDependencies || {}, name) &&
    !["dependencies", "optionalDependencies", "peerDependencies"].some((key) =>
      Object.hasOwn(pkg[key] || {}, name),
    )
  );
}
// A command may also expose a library to the files it runs. Respect the
// package's export map, including separate entries for require() and import.
function mainEntry(meta, kind = "require") {
  if (!meta?.exports)
    return typeof meta?.main === "string" ? meta.main : "index.js";
  let entry = meta.exports["."] ?? meta.exports;
  for (
    let depth = 0;
    depth < 6 && entry && typeof entry === "object";
    depth++
  ) {
    const key = Object.keys(entry).find((name) =>
      ["node", kind, "default"].includes(name),
    );
    if (!key) return "";
    entry = entry[key];
  }
  return typeof entry === "string" && entry.startsWith("./") ? entry : "";
}
const declarations = new Map();
const positions = new Map();
const writes = new Map();
const parents = new Map();
const {
  mappedImports,
  versionFallback,
  pluginPaths,
  localImports,
  finiteRequires,
  loaderPaths,
  cachedSource,
  resolvedPaths,
  fileImports,
  adjacentSources,
  boundImports,
  lookupRoots,
} = require("./imports.cjs");
const { entryArguments, pluginNames } = require("./local-modules.cjs");
const lookup = new Map();
const dynamicEntries = new Set();
const runtimeGraph = require("./runtime-graph.cjs");
const dynamicFiles = new Set();
let loading = Promise.resolve();
const embedded = new Map();
const binariesForChildren = new Set();
embedded.bytes = 0;
const forwards = new Map();
const forwardedFiles = new Map();
const extraModules = JSON.parse(fs.readFileSync("modules.json", "utf8"));
let plugins = [];
const browserEntries = new Map();
const browserServices = [];
let expatModule;
const {
  inspectSource,
  exitsWithout,
  hasCommonExport,
  conditionalRequire,
  trackEntries,
  forwardedCommand,
  delegatedLauncher,
  forwardedModules,
} = require("./inspect.cjs");
const error = (text) => ({ errors: [{ text }] });
// Sloppy CommonJS permits identifiers that are reserved inside a module.
// Rename bindings with esbuild's scope analysis, never text substitution.
const strictNames =
  /\b(?:implements|interface|package|private|protected|public|static|yield|let)\b/;
const strictBinding =
  /(?:\b(?:const|var|let)\s+|[,(]\s*)(?:implements|interface|package|private|protected|public|static|yield|let)\s*(?:[,);=]|$)|\b(?:implements|interface|package|private|protected|public|static|yield|let)\s*=>/;
const extension = (file) => {
  const ext = path.extname(file);
  if ([".ts", ".mts", ".cts"].includes(ext)) return "ts";
  if ([".jsx", ".tsx", ".json"].includes(ext)) return ext.slice(1);
  return "js";
};
const exportsValue = new Map();
function requireTarget(file) {
  if (!exportsValue.has(file)) {
    const custom =
      /\.[cm]?js$/.test(file) &&
      fs.statSync(file).size <= 2 << 20 &&
      hasCommonExport(fs.readFileSync(file, "utf8"));
    exportsValue.set(file, custom);
  }
  return exportsValue.get(file)
    ? { path: file + ".cjs", namespace: "interop" }
    : { path: file };
}
// Pre-bundled ESM commands can wrap createRequire() in another chunk and
// forward literal builtin names through a minified helper. Link only the
// referenced browser adapters, keeping optional modules lazy.
function linkBuiltins(source, core, shared) {
  return forwardedModules(source, shared).filter(
    (name) =>
      isBuiltin("node:" + name) && fs.existsSync(path.join(core, name + ".js")),
  );
}

// Esbuild lowers async functions into generators. Bind only the emitted
// continuation pair, leaving arbitrary guest calls and Promise.prototype alone.
// This is a verified compiler distribution, but still check the helper shape.
async function bindContinuations(source, loader, sourcefile) {
  if (!source.includes("AsyncLocalStorage") || !/\basync\b/.test(source))
    return source;
  const options = {
    loader,
    sourcefile,
    tsconfigRaw: {},
    legalComments: "inline",
    supported: { "async-await": false },
  };
  let result;
  try {
    result = await esbuild.transform(source, options);
  } catch (error) {
    if (!error.errors?.every((e) => e.text.includes("Top-level await")))
      throw error;
    result = await runtimeGraph.withTopLevel(source, options, esbuild);
    if (!result) return source;
  }
  const call = "Promise.resolve(x.value).then(fulfilled, rejected)";
  if (!result.code.includes(call)) return source;
  const helper =
    /var __async\d* = \(__this, __arguments, generator\) => \{[\s\S]{0,1100}var step = \(x\) => x\.done \? resolve\(x\.value\) : $/;
  const start = result.code.indexOf(call);
  if (
    start !== result.code.lastIndexOf(call) ||
    source.includes(call) ||
    !helper.test(result.code.slice(Math.max(0, start - 1200), start))
  )
    return source;
  notices.add(
    "Binding async continuations in modules that use AsyncLocalStorage.",
  );
  return result.code.replace(
    call,
    "Promise.resolve(x.value).then(globalThis.__bindContinuation?.(fulfilled) ?? fulfilled, globalThis.__bindContinuation?.(rejected) ?? rejected)",
  );
}

const builtins = {
  name: "browser-command",
  setup(build) {
    build.onResolve({ filter: /.*/ }, async (args) => {
      if (args.pluginData?.checking) return;
      if (args.kind === "entry-point") return { path: runtime };
      if (args.namespace === "lazy-core" && isBuiltin(args.path))
        return { path: args.path.slice(5), namespace: "builtin" };
      if (args.path.startsWith("command:core/") && inDir(args.importer, root)) {
        const name = args.path.slice("command:core/".length);
        if (isBuiltin("node:" + name))
          return { path: name, namespace: "lazy-core" };
      }
      if (args.namespace === "interop" && args.path === "namespace")
        return { path: args.importer.slice(0, -4) }; // Drop the virtual CommonJS suffix.
      if (args.importer === runtime && args.path === "command:bins")
        return { path: "bins", namespace: "dispatcher" };
      if (args.namespace === "dispatcher" && /^bin:\d+$/.test(args.path))
        return {
          path: [...commands, ...children][Number(args.path.slice(4))][1],
        };
      if (args.namespace === "dispatcher" && /^plugin:\d+$/.test(args.path)) {
        const file = plugins[Number(args.path.slice(7))][1];
        // Keep the public module identity in the staged package, even
        // when the implementation lives in an internal browser adapter.
        return requireTarget(browserEntries.get(file) || file);
      }
      if (
        args.importer === path.join(core, "node-expat.mjs") &&
        args.path === "command:expat" &&
        expatModule
      )
        return { path: expatModule };
      if (args.importer === runtime && args.path === "./node-clock.mjs")
        return { path: clock };
      if (
        inDir(args.importer, core) ||
        args.importer === runtime ||
        args.namespace === "builtin"
      ) {
        const target = path.resolve(args.resolveDir, args.path);
        if (!inDir(target, core))
          return error("Unexpected runtime import: " + args.path);
        const resolved =
          !path.extname(target) && fs.existsSync(target + ".js")
            ? target + ".js"
            : target;
        return { path: resolved };
      }
      if (!inDir(args.importer, root)) return error("Unknown import source");
      if (isBuiltin(args.path)) {
        const name = args.path.replace(/^node:/, "");
        if (
          /^(?:cluster|child_process|net|tls|http[s]?|http2|dns|worker_threads|dgram|vm|v8|repl)(?:\/|$)/.test(
            name,
          )
        )
          notices.add(name + " cannot provide host services in the browser");
        return { path: name, namespace: "builtin" };
      }
      // Empty data modules are used as a dynamic-import feature probe.
      if (
        args.kind === "dynamic-import" &&
        args.path === "data:text/javascript,"
      )
        return { path: "empty", namespace: "empty" };
      if (/^[a-zA-Z]+:|^[/\\]/.test(args.path))
        return error(
          "Only relative or npm imports are supported: " + args.path,
        );
      if (
        args.path.startsWith(".") &&
        !inDir(path.resolve(args.resolveDir, args.path), root) &&
        path.resolve(args.resolveDir, args.path) !== root
      )
        return error("An import leaves the program folder: " + args.path);
      // A path-only loader can explicitly put its own lib first. For
      // example "pkg/package" may refer to lib/pkg/package.js even if
      // conventional Node lookup would find pkg/package.json.
      if (
        args.kind === "require-call" &&
        lookup.size &&
        /^(?:@?[\w-]+\/)+[\w.-]+$/.test(args.path)
      ) {
        for (const [entry, item] of lookup) {
          if (
            path.dirname(args.importer) !== path.dirname(entry) &&
            !item.paths.some((dir) => inDir(args.importer, dir))
          )
            continue;
          for (const dir of item.before) {
            const file = path.resolve(dir, args.path);
            if (!inDir(file, dir)) continue;
            const target = await build.resolve("./" + args.path, {
              kind: args.kind,
              resolveDir: dir,
              pluginData: { checking: true },
            });
            if (
              !target.errors.length &&
              inDir(target.path, dir) &&
              !target.external
            )
              return requireTarget(target.path);
          }
        }
      }
      const resolved = await build.resolve(args.path, {
        kind: args.kind,
        resolveDir: args.resolveDir,
        importer: args.importer,
        pluginData: { checking: true },
      });
      if (resolved.errors.length) {
        if (
          (args.kind === "require-call" &&
            conditionalRequire(
              fs.readFileSync(args.importer, "utf8"),
              args.path,
            )) ||
          (args.kind === "require-call" && devOnly(args.importer, args.path)) ||
          (args.kind === "dynamic-import" && !args.path.startsWith("."))
        ) {
          if (
            launchers.has(args.importer) &&
            exitsWithout(fs.readFileSync(args.importer, "utf8"), args.path)
          )
            missingAtStartup.add(args.path);
          notices.add("Conditional dependency unavailable: " + args.path);
          return { path: args.path, namespace: "unavailable" };
        }
        if (args.path.endsWith(".node"))
          return error("Native Node addons are unavailable in the browser");
        return; // esbuild preserves optional require() inside a try block.
      }
      if (!inDir(resolved.path, root) || resolved.external)
        return error("Dependency outside the staged program: " + args.path);
      if (browserEntries.has(resolved.path))
        resolved.path = browserEntries.get(resolved.path);
      if (!parents.has(resolved.path))
        parents.set(resolved.path, virtualName(args.importer));
      return args.kind === "require-call"
        ? requireTarget(resolved.path)
        : { path: resolved.path };
    });
    build.onLoad(
      { filter: /.*/, namespace: "lazy-core" },
      ({ path: name }) => ({
        contents:
          "globalThis.registerCore(" +
          JSON.stringify(name) +
          ",()=>require(" +
          JSON.stringify("node:" + name) +
          "))",
        loader: "js",
      }),
    );
    build.onLoad({ filter: /.*/, namespace: "interop" }, () => ({
      contents: "module.exports = require('namespace')['module.exports']",
      loader: "js",
    }));
    build.onLoad({ filter: /.*/, namespace: "empty" }, () => ({
      contents: "export {};",
      loader: "js",
    }));
    build.onLoad(
      { filter: /.*/, namespace: "unavailable" },
      ({ path: name }) => ({
        contents:
          "throw Object.assign(Error(" +
          JSON.stringify("Unavailable dependency: " + name) +
          '),{code:"MODULE_NOT_FOUND"})',
        loader: "js",
      }),
    );
    // One static import per selected binary. The program and all dependencies
    // are linked once. The worker only initializes the active import graph.
    build.onLoad({ filter: /.*/, namespace: "dispatcher" }, async () => {
      // Plugin-based CLIs resolve config and plugins by name. Permit only
      // direct dependencies of the selected package. Never search the host.
      const registry = [];
      for (const name of plugins) {
        const found = await build.resolve(name, {
          kind: "require-call",
          resolveDir: root,
          pluginData: { checking: true },
        });
        if (!found.errors.length && !found.external && inDir(found.path, root))
          registry.push([name, found.path]);
      }
      plugins = [...registry, ...lateModules];
      const declared = plugins.map(
        ([name, file], i) =>
          "[" +
          JSON.stringify(name) +
          "," +
          JSON.stringify(virtualName(file)) +
          ",()=>require('plugin:" +
          i +
          "')]",
      );
      const cases = [...commands, ...children].map(
        ([name, file], i) =>
          "case " +
          JSON.stringify(name) +
          ": return [" +
          JSON.stringify(virtualName(file)) +
          ', () => import("bin:' +
          i +
          '")];',
      );
      return {
        loader: "js",
        contents:
          "export const registered=[" +
          declared.join(",") +
          "];\nexport default function select(name){switch(name){" +
          cases.join("") +
          '}throw Error("Unknown package command")}',
      };
    });
    build.onLoad({ filter: /.*/, namespace: "builtin" }, (args) => {
      const file = path.join(core, args.path + ".js");
      let contents;
      if (args.path === "process")
        contents = "module.exports=globalThis.process";
      else if (args.path === "readline" || args.path === "readline/promises")
        contents =
          "module.exports=require('./node-lines.mjs')" +
          (args.path.endsWith("/promises") ? ".promises" : "");
      else if (args.path === "path/win32" || args.path === "path/posix")
        contents =
          "module.exports=require('./path.js').default." + args.path.slice(5);
      else if (args.path === "console")
        contents = "module.exports=globalThis.console";
      else if (args.path === "vm" && trusted) {
        notices.add(
          "Trusted VM wrappers share worker globals. No isolated realms or script timeouts.",
        );
        contents = "module.exports={...require('./node-vm.mjs')}";
      } else if (
        args.path === "wasi" &&
        fs.existsSync(path.join(core, "node-wasi.mjs"))
      )
        contents = "module.exports={...require('./node-wasi.mjs')}";
      else if (
        args.path === "inspector" ||
        args.path === "inspector/promises"
      ) {
        // Feature detection is meaningful even though this worker cannot
        // attach a Node inspector to a host process.
        contents =
          "function unavailable(){throw Error('No Node inspector in a browser worker')}" +
          ";module.exports={url:()=>undefined,open:unavailable,close:unavailable," +
          "waitForDebugger:unavailable,Session:unavailable}";
      } else if (fs.existsSync(file) && inDir(file, core)) {
        contents =
          "const m=require(" +
          JSON.stringify(file) +
          "); module.exports=m.default || m";
        if (args.path === "module")
          contents +=
            ";module.exports.isBuiltin??=(n)=>typeof n==='string' && module.exports.builtinModules.includes(n.replace(/^node:/,''))" +
            // App files have no Node source map cache.
            ";module.exports.findSourceMap=()=>undefined" +
            ";module.exports.createRequire=globalThis.createLocalRequire" +
            ";module.exports._nodeModulePaths=globalThis.modulePaths" +
            ";module.exports._resolveFilename=(name,parent)=>globalThis.createLocalRequire(parent?.filename||process.argv[1]).resolveOriginal(name)";
        if (args.path === "module" && trusted)
          contents +=
            ";module.exports._extensions=globalThis.require.extensions" +
            ";module.exports._cache=globalThis.require.cache" +
            ";module.exports._preloadModules=(names=[])=>names.forEach(n=>globalThis.require(n))" +
            ";module.exports.runMain=(name=process.argv[1])=>globalThis.require(name)" +
            ";module.exports=Object.assign(globalThis.WorkspaceModule,module.exports);module.exports.Module=module.exports";
        if (args.path === "buffer")
          contents +=
            ";module.exports.constants??=Object.freeze({MAX_LENGTH:module.exports.kMaxLength??0x7fffffff,MAX_STRING_LENGTH:0x1fffffe8})";
        if (args.path === "zlib")
          contents +=
            ";module.exports.constants??=Object.freeze(Object.fromEntries(Object.entries(module.exports).filter(([k,v])=>/^Z_/.test(k)&&typeof v==='number')))";
        if (
          args.path === "zlib" &&
          fs.existsSync(path.join(core, "node-brotli.mjs"))
        ) {
          contents += `;module.exports=require('./node-brotli.mjs').extend(module.exports,()=>{
            const base=__PUBLIC_PROGRAM__ ? "/node_modules/"+__PUBLIC_PROGRAM__ : "/app";
            return require("./fs.js").default.readFileSync(base+"/.runtime/brotli.wasm");
          },require("./stream.js").Transform)`;
          notices.add(
            "Brotli streams buffer up to 16 MiB. Output is emitted on finish.",
          );
        }
        if (args.path === "tty")
          contents +=
            ";module.exports.WriteStream.prototype.hasColors??=()=>false" +
            ";module.exports.WriteStream.prototype.getColorDepth??=()=>1";
        if (args.path === "util")
          contents += `;module.exports.isDeepStrictEqual??=(a,b)=>{
            try { require("./assert.js").default.deepStrictEqual(a,b); return true }
            catch (error) { if (error.code==="ERR_ASSERTION" || error.name==="AssertionError") return false; throw error }
          }`;
        // @jspm/core's arrayBuffer calls a shadowed local. Build the byte
        // consumers on the library's working Blob consumer instead.
        if (args.path === "stream/consumers")
          contents += `;const {blob}=module.exports;
            const arrayBuffer=async input=>(await blob(input)).arrayBuffer();
            module.exports={...module.exports,arrayBuffer,buffer:async input=>globalThis.Buffer.from(await arrayBuffer(input))}`;
        if (args.path === "querystring")
          contents +=
            ";module.exports.escape??=(s)=>encodeURIComponent(String(s))";
        if (args.path === "http" || args.path === "https")
          contents +=
            ";module.exports={...module.exports,...require('./node-http.mjs')}";
        if (args.path === "v8")
          contents +=
            ";module.exports={...module.exports,...require('./node-v8.mjs')}";
        if (args.path === "diagnostics_channel")
          contents +=
            ";module.exports.tracingChannel=require('./node-tracing.mjs').tracingChannel";
        if (args.path === "async_hooks")
          contents +=
            ";Object.assign(module.exports,require('./node-context.mjs'))";
        // Return the same tracked handles for node:timers and ambient timers.
        if (args.path === "timers")
          contents +=
            ";for(const kind of ['Timeout','Immediate','Interval'])for(const verb of ['set','clear'])module.exports[verb+kind]=globalThis[verb+kind]";
        if (args.path === "worker_threads")
          contents +=
            ";module.exports={...module.exports,...require('./node-ports.mjs')}" +
            (children.length
              ? ";Object.assign(module.exports,require('./node-threads.mjs').threadExports())"
              : "");
        if (args.path === "events")
          contents +=
            ";module.exports.EventEmitterAsyncResource=require('./node-context.mjs').eventResource(module.exports.EventEmitter)" +
            ";module.exports.addAbortListener=require('./node-context.mjs').addAbortListener";
        // The browser library's hash streams cache an older StringDecoder.
        // Convert only the requested output encoding after digesting normally.
        if (args.path === "crypto")
          contents += `;module.exports.hash??=((algorithm,data,options="hex")=>{
             const encoding=typeof options==="string"?options:options?.outputEncoding??"hex";
             const h=module.exports.createHash(algorithm).update(data);
             return encoding==="buffer"?h.digest():h.digest(encoding);
          });
          for(const factory of ["createHash","createHmac"]){
            const create = module.exports[factory];
            if(!create) continue;
            module.exports[factory]=function(...args) {
              const hash=create.apply(this,args);
              const digest=hash.digest;
              hash.digest=function(encoding){
                return encoding==="base64url"
                  ? globalThis.Buffer.from(digest.call(this)).toString("base64url")
                  : digest.call(this,encoding);
              };
              return hash;
            }
          }`;
        // Node's legacy Stream constructor is an EventEmitter, not Readable.
        if (args.path === "stream")
          contents += ";module.exports=module.exports.Stream";
        if (args.path === "child_process")
          contents +=
            ";module.exports={...module.exports,...require('./node-system.mjs')}" +
            (children.length
              ? ";module.exports.fork=globalThis.__fork;module.exports.spawn=globalThis.__fork.spawn"
              : "");
        // A browser checks the receiver of Performance methods. Export bound
        // functions so they also work when copied onto an adapter object.
        if (args.path === "perf_hooks")
          contents +=
            ';for (const k of ["now","mark","measure","clearMarks"]) if(globalThis.performance[k]) module.exports.performance[k]=globalThis.performance[k].bind(globalThis.performance)';
      } else {
        notices.add(
          "Missing Node module " +
            args.path +
            ". Check the selected operation.",
        );
        contents =
          "throw Error(" +
          JSON.stringify("Browser does not implement node:" + args.path) +
          ")";
      }
      return { contents, loader: "js", resolveDir: core };
    });
    build.onLoad({ filter: /.*/, namespace: "file" }, async (args) => {
      if (args.path === runtime || args.path === clock) return;
      if (inDir(args.path, core)) {
        // The pinned browser library defaults to /. Keep its path and memfs
        // modules in step with the application's virtual working directory.
        const contents = fs
          .readFileSync(args.path, "utf8")
          .replace(
            "var cwd = function() { return '/'; };",
            "var cwd = () => globalThis.process?.cwd?.() || '/work';",
          )
          // The pinned StringDecoder predates Node's base64url spelling.
          // Keep its normal 3-byte buffering across chunk boundaries.
          .replace(
            "function StringDecoder(encoding) {",
            `function StringDecoder(encoding) {
            if (encoding==="base64url") {
              const d = new StringDecoder("base64");
              const url = s => s.replaceAll("+","-").replaceAll("/","_").replace(/=+$/,"");
              this.encoding=encoding;
              this.write = b => url(d.write(b));
              this.end = b => url(d.end(b));
              return;
            }`,
          );
        return { contents, loader: "js", resolveDir: path.dirname(args.path) };
      }
      if (!inDir(args.path, root))
        return error("Attempted to read an unstaged file");
      const file = virtualName(args.path);
      const loader = extension(args.path);
      let contents =
        lookup.get(args.path)?.source || fs.readFileSync(args.path, "utf8");
      if (loader === "js") {
        if (
          browserEntries.size &&
          path.basename(args.path) === "browser.js" &&
          [...browserEntries.values()].includes(args.path)
        )
          contents = require("./esbuild-service.cjs").bridge(contents);
        if (process.argv[2] === "registry") {
          contents = cachedSource(contents, args.path);
          contents = require("./inspect.cjs").topLevelAssignments(contents);
        }
        contents = boundImports(contents);
      }
      const shared = [];
      let indexed = [];
      const lazy =
        loader !== "json" ? linkBuiltins(contents, core, shared) : [];
      if (process.argv[2] === "registry" && loader === "js") {
        const own =
          !file.includes("/node_modules/") ||
          binariesForChildren.has(args.path);
        if (usesLoader && !own)
          shared.push(...runtimeGraph.references(contents, args.path, root));
        contents = finiteRequires(contents, args.path, root);
        contents = adjacentSources(contents, args.path, root, embedded);
        if (
          own ||
          /\brequire\s*\(\s*\w+\.(?:join|resolve)\s*\(\s*__dirname\s*,\s*['"][\w-]+['"]\s*,\s*\w+\s*\)/.test(
            contents,
          )
        )
          indexed = pluginPaths(contents, args.path, root, embedded);
        if (own) {
          contents = loaderPaths(contents, args.path, root, shared, embedded);
          contents = localImports(contents, args.path, root, embedded);
          contents = fileImports(
            contents,
            args.path,
            root,
            forwardedFiles.get(args.path),
            embedded,
          );
          contents = mappedImports(contents, args.path, root);
          if (!file.includes("/node_modules/")) {
            const fallback = versionFallback(contents);
            if (fallback !== contents) {
              notices.add(
                "A CLI version lookup falls back to its installed manifest if package.json is absent.",
              );
              contents = fallback;
            }
          }
        }
        if (
          own ||
          contents.includes(".map(") ||
          contents.includes("require.resolve(")
        )
          contents = await resolvedPaths(
            contents,
            args.path,
            root,
            embedded,
            build,
            trusted ? dynamicEntries : null,
          );
        if (dynamicEntries.size) {
          const entries = [...dynamicEntries];
          dynamicEntries.clear();
          const coreNames = new Set();
          loading = loading.then(() =>
            runtimeGraph.graph(build, root, entries, dynamicFiles, coreNames),
          );
          await loading;
          for (const name of coreNames)
            if (fs.existsSync(path.join(core, name + ".js"))) lazy.push(name);
        }
      }
      if (
        loader !== "json" &&
        /\bstdin\b|\bopenStdin\b|\bread(?:File)?(?:Sync)?\(\s*0\b/i.test(
          contents,
        )
      )
        readers.add(relative(args.path));
      if (
        loader !== "json" &&
        (loader !== "js" ||
          /__dirname|__filename|import\.meta\b|require\.main|module\.(?:parent|filename|path)\b/.test(
            contents,
          ))
      ) {
        const address =
          "file://" + file.split("/").map(encodeURIComponent).join("/");
        const meta = {
          url: address,
          filename: file,
          dirname: path.posix.dirname(file),
          main: launchers.has(args.path),
        };
        let binding = "__commandModuleMeta";
        while (contents.includes(binding)) binding += "_";
        const defines = {
          __filename: JSON.stringify(file),
          __dirname: JSON.stringify(path.posix.dirname(file)),
          "module.filename": JSON.stringify(file),
          "module.path": JSON.stringify(path.posix.dirname(file)),
          "module.parent": JSON.stringify(
            launchers.has(args.path)
              ? null
              : { filename: parents.get(args.path) },
          ),
          "import.meta": binding,
          "require.main": launchers.has(args.path)
            ? "module"
            : "globalThis.__entryModule",
        };
        if (
          expatModule &&
          args.path === path.join(path.dirname(expatModule), "expat.js")
        ) {
          // Single-file Emscripten glue uses Node's module paths. It sees
          // both the Node adapter and WorkerGlobalScope unless scoped here.
          defines["globalThis.WorkerGlobalScope"] = "undefined";
        }
        const result = await esbuild.transform(contents, {
          loader,
          sourcefile: file,
          define: defines,
          tsconfigRaw: {},
        });
        contents = result.code;
        if (contents.includes(binding)) {
          // Preserve the shebang and directive prologue. Every module gets
          // its own virtual address, including "resolve" in import.meta.
          const start = /^(?:#![^\n]*\n)?(?:["']use strict["'];\n)?/.exec(
            contents,
          )[0].length;
          const declaration =
            "const " +
            binding +
            "=globalThis.commandModuleMeta(" +
            JSON.stringify(meta) +
            ");\n";
          contents =
            contents.slice(0, start) + declaration + contents.slice(start);
        }
      }
      if (loader !== "json") {
        const options = file.includes("/node_modules/") ? null : [];
        const slots = [];
        const output = launchers.has(args.path) ? [] : null;
        contents = inspectSource(
          contents,
          options,
          slots,
          trusted || forwards.size > 0 || extraModules.length > 0,
          output,
        );
        if (forwards.has(args.path)) {
          const { file, request } = forwards.get(args.path);
          contents =
            "globalThis.__launchFile = [" +
            JSON.stringify(file) +
            ",()=>import(" +
            JSON.stringify(request) +
            ")];\n" +
            contents.replace(/^#![^\n]*/, "");
        }
        if (output?.length) writes.set(relative(args.path), output);
        // If the CLI already imports its own CommonJS library, share that
        // instance with test files. Do not pull an unreferenced library in.
        if (
          library &&
          [library.path, library.path + ".js"].includes(args.path) &&
          /\bmodule\.exports\b/.test(contents)
        )
          contents +=
            "\n;globalThis.registerLibrary(" +
            JSON.stringify(library.name) +
            ",module.exports);";
        // Some custom lookup loaders ask for a previously loaded module by
        // its program-relative name. Reuse the linked CommonJS instance.
        if (lookup.size && /\bexports\b/.test(contents)) {
          for (const { paths } of lookup.values()) {
            for (const folder of paths) {
              if (!inDir(args.path, folder)) continue;
              const id = path
                .relative(folder, args.path)
                .split(path.sep)
                .join("/")
                .replace(/\.c?js$/, "");
              contents +=
                "\n;globalThis.registerLinked(" +
                JSON.stringify(id) +
                "," +
                JSON.stringify(file) +
                ",()=>module.exports);";
            }
          }
        }
        if (slots.length)
          positions.set(
            relative(args.path),
            slots.sort((a, b) => a.index - b.index),
          );
        if (options?.length) declarations.set(relative(args.path), options);
      }
      if (loader !== "json" && !file.includes("/node_modules/"))
        contents = trackEntries(contents);
      if (
        loader === "js" &&
        strictNames.test(contents) &&
        /\b(?:require\s*\(|module\.exports\b)/.test(contents) &&
        !/['"]use strict['"]/.test(contents) &&
        strictBinding.test(contents) &&
        require("./inspect.cjs").isScript(contents)
      ) {
        const normalized = await esbuild.transform(contents, {
          sourcefile: file,
          loader,
          minifyIdentifiers: true,
          format: "cjs",
          keepNames: true,
          tsconfigRaw: {},
        });
        contents = normalized.code;
      }
      if (
        indexed.length ||
        (shared.length && (usesLoader || !file.includes("/node_modules/")))
      ) {
        const injected = indexed;
        for (const name of new Set(shared)) {
          if (isBuiltin(name)) continue;
          const item = await build.resolve(name, {
            kind: "require-call",
            resolveDir: path.dirname(args.path),
            importer: args.path,
            pluginData: { checking: true },
          });
          if (
            item.errors.length ||
            item.external ||
            !inDir(item.path, root) ||
            !/\.(?:[cm]?js|json)$/.test(item.path)
          )
            continue;
          const spec = JSON.stringify(name);
          injected.push(
            "globalThis.registerLinked(" +
              spec +
              "," +
              JSON.stringify(virtualName(item.path)) +
              ",()=>require(" +
              spec +
              "));",
          );
        }
        if (injected.length) {
          const offset = /^#![^\n]*\n/.exec(contents)?.[0].length || 0;
          contents =
            contents.slice(0, offset) +
            injected.join("\n") +
            "\n" +
            contents.slice(offset);
        }
      }
      if (lazy.length) {
        const imports = lazy
          .map((name) => 'import "command:core/' + name + '";')
          .join("\n");
        const offset = /^#![^\n]*\n/.exec(contents)?.[0].length || 0;
        contents =
          contents.slice(0, offset) + imports + "\n" + contents.slice(offset);
      }
      if (loader !== "json")
        contents = await bindContinuations(contents, loader, file);
      return { contents, loader, resolveDir: path.dirname(args.path) };
    });
  },
};

async function compile() {
  for (const entry of launchers)
    if (!inDir(entry, root)) throw Error("Invalid entry path");
  for (const command of commands) {
    const [, entry] = command;
    if (fs.statSync(entry).size > 8192) continue;
    const target = delegatedLauncher(fs.readFileSync(entry, "utf8"));
    if (!target) continue;
    const file = path.resolve(path.dirname(entry), target);
    if (
      !inDir(file, root) ||
      !fs.existsSync(file) ||
      !fs.statSync(file).isFile()
    )
      continue;
    command[1] = file;
    notices.add(
      "Using delegated CLI " +
        relative(file) +
        " for a single run without watch restarts.",
    );
  }
  launchers.clear();
  for (const [, entry] of commands) launchers.add(entry);
  for (const entry of launchers) {
    if (fs.statSync(entry).size > 8192) continue;
    const text = fs.readFileSync(entry, "utf8");
    if (process.argv[2] === "registry")
      entryArguments(text, entry, root, forwardedFiles);
    const request = forwardedCommand(text);
    if (!request) continue;
    const file = path.resolve(path.dirname(entry), request);
    if (
      inDir(file, root) &&
      !launchers.has(file) &&
      fs.existsSync(file) &&
      fs.statSync(file).isFile()
    )
      forwards.set(entry, { file: virtualName(file), request });
  }
  const manifest = path.join(root, "package.json");
  const metadata = fs.existsSync(manifest)
    ? JSON.parse(fs.readFileSync(manifest, "utf8"))
    : null;
  if (trusted && metadata?.dependencies && process.argv[2] === "registry") {
    plugins = pluginNames(metadata, root);
  }
  // Each explicit dependency gets a finite, lazy entry. Resolving an
  // unrecognized name at runtime never starts a fetch or evaluates source.
  plugins = [
    ...new Set([
      ...extraModules.filter((name) => !isBuiltin(name)),
      ...plugins,
    ]),
  ];
  // A package may expose finite named subpaths but no bare default
  // (e.g. an ABI-specific adapter). Link only explicit, small export maps.
  const exportsByName = [],
    binaries = [];
  for (const name of extraModules) {
    const file = path.resolve(root, "node_modules", name, "package.json");
    if (!inDir(file, root) || !fs.existsSync(file)) continue;
    const pkg = JSON.parse(fs.readFileSync(file, "utf8"));
    // A developer-selected CLI-only package can be a subprocess target.
    // Never expose arbitrary .bin entries or execute a workspace path.
    if (trusted && !pkg.main && !pkg.exports && pkg.bin) {
      const bins =
        typeof pkg.bin === "string" ? [pkg.bin] : Object.values(pkg.bin);
      if (
        bins.length === 1 &&
        typeof bins[0] === "string" &&
        /\.[cm]?js$/.test(bins[0])
      ) {
        const target = path.resolve(path.dirname(file), bins[0]);
        if (
          inDir(target, path.dirname(file)) &&
          fs.existsSync(target) &&
          fs.statSync(target).isFile() &&
          fs.statSync(target).size <= 512000
        )
          binaries.push(target);
      }
    }
    // esbuild-wasm ships a Node front-end (subprocess) and a browser
    // front-end. Only a developer's explicitly added adapter opts into
    // starting the latter, using the exact Wasm in that npm distribution.
    if (
      pkg.name === "esbuild-wasm" &&
      pkg.main === "lib/main.js" &&
      pkg.browser === "lib/browser.js"
    ) {
      const base = path.dirname(file);
      const wasm = path.join(base, "esbuild.wasm"),
        browser = path.join(base, pkg.browser);
      if (fs.existsSync(wasm) && fs.existsSync(browser)) {
        browserEntries.set(path.join(base, pkg.main), browser);
        browserServices.push([name, "esbuild", virtualName(wasm)]);
        notices.add(
          "Initializing " +
            name +
            " from the bundled esbuild-wasm browser API.",
        );
      }
    }
    if (
      name === "node-expat" &&
      pkg.name === "expat-wasm" &&
      pkg.version === "5.0.2" &&
      pkg.main === "lib/index.js"
    ) {
      expatModule = path.join(path.dirname(file), pkg.main);
      browserEntries.set(expatModule, path.join(core, "node-expat.mjs"));
      browserServices.push([name, "expat"]);
      notices.add(
        "Using Expat Wasm for node-expat. Basic parser events only, without DTDs, external entities or pause/resume.",
      );
    }
    if (name === "@swc/core" && pkg.name === "@swc/wasm") {
      browserServices.push([name, "transform-files"]);
      notices.add(
        "Using the bundled SWC WebAssembly transform API for workspace files.",
      );
    }
    const { exports: entries } = pkg;
    if (
      !entries ||
      typeof entries !== "object" ||
      Object.keys(entries).length > 64
    )
      continue;
    for (const [key, value] of Object.entries(entries)) {
      const file =
        typeof value === "string" ? value : (value?.require ?? value?.default);
      if (
        (value?.require === key + "/index.js" ||
          ((trusted || !Object.hasOwn(entries, ".")) &&
            Object.keys(entries).length <= 16)) &&
        key !== "./package.json" &&
        /^\.\/[\w-][\w.-]{0,79}$/.test(key) &&
        typeof file === "string" &&
        /\.(?:[cm]?js|json)$/.test(file) &&
        exportsByName.length < 32
      )
        exportsByName.push(name + key.slice(1));
    }
  }
  plugins.push(...exportsByName);
  if (trusted && metadata?.name) {
    const main = path.resolve(root, mainEntry(metadata));
    if (inDir(main, root)) library = { path: main, name: metadata.name };
  }
  if (process.argv[2] === "registry" && launchers.size === 1) {
    for (const entry of [...launchers, ...binaries]) {
      if (fs.statSync(entry).size > 65536) continue;
      const roots = lookupRoots(fs.readFileSync(entry, "utf8"), entry, root);
      if (roots) lookup.set(entry, roots);
    }
  }
  if (trusted) {
    const discovered = runtimeGraph.scripts(root, launchers);
    for (const entry of new Set([...discovered.children, ...binaries])) {
      if (launchers.has(entry)) continue;
      if (children.length >= 16) throw Error("Too many linked child commands");
      children.push([virtualName(entry), entry]);
      binariesForChildren.add(entry);
      if (binaries.includes(entry)) embedded.set(virtualName(entry), 0);
    }
    if (
      children.length &&
      process.argv[2] === "registry" &&
      (discovered.modules.length ||
        (discovered.children.length && metadata?.exports?.["."]))
    ) {
      const main = path.resolve(root, mainEntry(metadata));
      const files = new Set(discovered.modules);
      // A child loader can resolve the ESM entry from the virtual manifest
      // before asking for its absolute path. Expose it alongside the CJS entry
      // without replacing what a bare require() resolves to.
      for (const file of [
        main,
        path.resolve(root, mainEntry(metadata, "import")),
      ]) {
        if (
          inDir(file, root) &&
          fs.existsSync(file) &&
          fs.statSync(file).isFile()
        )
          files.add(file);
      }
      for (const file of files) {
        if (launchers.has(file) || fs.statSync(file).size > 512000) continue;
        lateModules.push([
          file === main ? metadata.name : virtualName(file),
          file,
        ]);
        embedded.set(virtualName(file), 0);
      }
      notices.add("Linked " + lateModules.length + " deferred module entries.");
    }
    if (children.length)
      notices.add(
        "Linked " +
          children.length +
          " local child scripts for isolated workers.",
      );
  }
  const result = await esbuild.build({
    nodePaths: [...lookup.values()].flatMap((item) => item.paths),
    entryPoints: [runtime],
    plugins: [builtins],
    platform: "node",
    format: "esm",
    target: "es2022",
    mainFields: ["main", "module"],
    conditions: ["node"],
    bundle: true,
    splitting: false,
    minify: true,
    keepNames: true,
    legalComments: "inline",
    tsconfigRaw: {},
    charset: "utf8",
    logLevel: "silent",
    metafile: true,
    outfile: "bundle.mjs",
    define: {
      __PUBLIC_PROGRAM__: JSON.stringify(
        lateModules.length &&
          typeof metadata?.name === "string" &&
          /^(?:@[a-z0-9][a-z0-9._~-]*\/)?[a-z0-9][a-z0-9._~-]*$/i.test(
            metadata.name,
          )
          ? metadata.name
          : "",
      ),
      __HAS_CHILDREN__: JSON.stringify(children.length > 0),
      __CHILDREN__: JSON.stringify(children.map(([name]) => name)),
      __WORKSPACE_CJS__: JSON.stringify(trusted),
      __COMMAND_MANIFEST__: JSON.stringify(metadata),
      __WEB_SERVICES__: JSON.stringify(browserServices),
    },
  });
  if (dynamicFiles.size) {
    // All files here are private staging copies of published modules.
    // Apply the same lowering before a secondary loader reads the source.
    for (const file of dynamicFiles) {
      embedded.set(virtualName(file), 0);
      if (!/\.c?js$/.test(file)) continue;
      const source = fs.readFileSync(file, "utf8");
      const compiled = await bindContinuations(source, "js", virtualName(file));
      if (compiled !== source) fs.writeFileSync(file, compiled);
    }
    notices.add(
      "Included " +
        dynamicFiles.size +
        " source and metadata files for the program’s own module loader.",
    );
  }
  for (const w of result.warnings) notices.add(w.text.slice(0, 240));
  const sources = Object.keys(result.metafile.inputs)
    .filter((p) => p.startsWith("program/"))
    .map((p) => p.slice(8))
    .sort();
  // Reachability keeps a flag or stdin stream in one launcher from producing
  // unrelated controls for its siblings in the same package.
  function describe(entry) {
    const queue = new Set(["program/" + relative(entry)]);
    const options = [],
      slots = [];
    let readsStdin = false;
    for (const id of queue) {
      const file = id.slice(8);
      if (launchers.has(path.resolve(root, file)) && file !== relative(entry))
        throw Error(
          "A selected launcher imports another one. Build these commands separately.",
        );
      if (readers.has(file)) readsStdin = true;
      if (positions.has(file)) slots.push(positions.get(file));
      if (declarations.has(file) && options.length < 512)
        options.push(...declarations.get(file));
      for (const item of result.metafile.inputs[id]?.imports || [])
        if (item.path.startsWith("program/")) queue.add(item.path);
    }
    return {
      options: options.sort().slice(0, 512),
      readsStdin,
      positions: slots.length === 1 ? slots[0] : [],
      writes: writes.get(relative(entry)) || [],
    };
  }
  fs.writeFileSync(
    "compiled.json",
    JSON.stringify({
      sources,
      brotli: Object.hasOwn(result.metafile.inputs, "core/node-brotli.mjs"),
      commands: Object.fromEntries(
        commands.map(([name, entry]) => [name, describe(entry)]),
      ),
      missingAtStartup: [...missingAtStartup].sort(),
      sourceFiles: [...embedded.keys()].map((n) => n.slice(5)).sort(),
      warnings: [...notices].slice(0, 16),
    }),
  );
}
compile()
  .catch((e) => {
    process.stderr.write(String(e.message || e));
    process.exitCode = 1;
  })
  .finally(() => esbuild.stop());
