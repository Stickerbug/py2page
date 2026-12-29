// Resolve finite, package-local plugin sets. A glob may be read at runtime to
// pick a formatter or backend, but all candidate code is bundled statically.
// Never enumerate the builder's node_modules or expose paths outside the tarball.
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const { parse } = require("./parser.cjs");
const { walk } = require("./inspect.cjs");
const { withinPackage, localChoices } = require("./local-modules.cjs");

const segment = /^[\w-]+\.(?:c?js)$/;
const folders = /^(?:(?:\.\.?|[\w-]+)\/)*[\w-]*$/;
const member = (n) =>
  n?.property?.name || n?.name || n?.expressions?.at(-1)?.property?.name;

function virtualFile(root, file) {
  return "/app/" + path.relative(root, file).split(path.sep).join("/");
}

// Register as a unit. A budget miss must not mark any file as bundled.
// The builder packs each member only once, ahead of every module.
function register(files, root, embedded) {
  const fresh = new Map();
  let size = 0;
  for (const file of files) {
    const stat = fs.statSync(file);
    if (!stat.isFile() || stat.size > 768000) return;
    const name = virtualFile(root, file);
    if (!embedded.has(name)) {
      fresh.set(name, stat.size);
      size += stat.size;
    }
    if (embedded.size + fresh.size > 256 || embedded.bytes + size > 2 << 20)
      return;
  }
  for (const [name, bytes] of fresh) embedded.set(name, bytes);
  embedded.bytes += size;
  return true;
}

// Some installed launchers print a version using the workspace manifest.
// A standalone document often has no package.json. Only supply the command's
// own manifest for a top-level version read. Never create a workspace file,
// intercept application configuration, or override a user's real manifest.
exports.versionFallback = (source) => {
  if (
    source.length > 512000 ||
    !source.includes("package.json") ||
    !source.includes("readFileSync") ||
    !source.includes(".version")
  )
    return source;
  let tree;
  try {
    tree = parse(source, {
      ecmaVersion: "latest",
      sourceType: "module",
      allowHashBang: true,
    });
  } catch {
    return source;
  }
  const fsNames = new Set(),
    pathNames = new Set(),
    resolveNames = new Set(),
    paths = new Set();
  for (const item of tree.body) {
    if (item.type === "ImportDeclaration") {
      const mod = item.source.value.replace(/^node:/, "");
      for (const spec of item.specifiers) {
        const name = spec.local.name;
        if (spec.type !== "ImportSpecifier") {
          if (mod === "fs") fsNames.add(name);
          if (mod === "path") pathNames.add(name);
        } else if (
          mod === "path" &&
          ["resolve", "join"].includes(spec.imported.name)
        ) {
          resolveNames.add(name);
        }
      }
      continue;
    }
    if (item.kind !== "const") continue;
    for (const { id, init } of item.declarations) {
      if (!id.name || !init) continue;
      if (init.type === "CallExpression") {
        const { callee, arguments: args } = init;
        if (callee.name === "require" && args.length === 1) {
          if (/^(?:node:)?fs$/.test(args[0].value)) fsNames.add(id.name);
          if (/^(?:node:)?path$/.test(args[0].value)) pathNames.add(id.name);
        }
        if (
          args.length === 2 &&
          args[1].value === "package.json" &&
          (resolveNames.has(callee.name) ||
            (pathNames.has(callee.object?.name) &&
              !callee.computed &&
              ["resolve", "join"].includes(callee.property.name))) &&
          args[0].callee?.object?.name === "process" &&
          !args[0].callee.computed &&
          args[0].callee.property.name === "cwd" &&
          args[0].arguments.length === 0
        )
          paths.add(id.name);
      }
      if (
        !/^(?:package)?version$/i.test(id.name) ||
        init.type !== "MemberExpression" ||
        init.computed ||
        init.property.name !== "version"
      )
        continue;
      const json = init.object;
      if (
        json.callee?.object?.name !== "JSON" ||
        json.callee.computed ||
        json.callee.property.name !== "parse" ||
        json.arguments.length !== 1
      )
        continue;
      let read = json.arguments[0];
      if (
        read.callee?.property?.name === "toString" &&
        !read.callee.computed &&
        read.arguments.length === 0
      )
        read = read.callee.object;
      const fs = read.callee?.object?.name;
      if (
        !fsNames.has(fs) ||
        read.callee.computed ||
        read.callee.property.name !== "readFileSync" ||
        !(
          read.arguments.length === 1 ||
          (read.arguments.length === 2 &&
            /^utf-?8$/i.test(read.arguments[1].value))
        )
      )
        continue;
      const arg = read.arguments[0];
      if (!paths.has(arg.name)) continue;
      return (
        source.slice(0, arg.start) +
        "(" +
        fs +
        ".existsSync(" +
        arg.name +
        ") ? " +
        arg.name +
        ' : "/app/package.json")' +
        source.slice(arg.end)
      );
    }
  }
  return source;
};

// A distribution may keep a finite list of source fragments next to the
// library and use list.map(file => require.resolve(file)) before reading them.
// Only resolve an exact map of relative literals. Keep the original expression
// when the callback has any other behavior or one file cannot be accounted for.
function mappedFiles(node, folder, root) {
  if (
    node.type !== "CallExpression" ||
    node.callee.property?.name !== "map" ||
    node.callee.object?.type !== "ArrayExpression" ||
    node.arguments.length !== 1
  )
    return;
  const fn = node.arguments[0];
  if (
    !["ArrowFunctionExpression", "FunctionExpression"].includes(fn.type) ||
    fn.params.length !== 1 ||
    fn.params[0].type !== "Identifier" ||
    fn.async ||
    fn.generator
  )
    return;
  const expr =
    fn.body.type !== "BlockStatement"
      ? fn.body
      : fn.body.body.length === 1 && fn.body.body[0].type === "ReturnStatement"
        ? fn.body.body[0].argument
        : null;
  if (
    expr?.type !== "CallExpression" ||
    expr.callee.object?.name !== "require" ||
    expr.callee.property?.name !== "resolve" ||
    expr.arguments.length !== 1 ||
    expr.arguments[0].name !== fn.params[0].name
  )
    return;
  const inputs = node.callee.object.elements;
  if (!inputs.length || inputs.length > 64) return;
  const files = [];
  for (const arg of inputs) {
    if (
      typeof arg?.value !== "string" ||
      !/^\.\.?\/(?:[\w.-]+\/)*[\w.-]+\.(?:[cm]?js|json)$/.test(arg.value)
    )
      return;
    const file = path.resolve(folder, arg.value);
    if (
      !file.startsWith(root + path.sep) ||
      !fs.existsSync(file) ||
      !fs.statSync(file).isFile()
    )
      return;
    files.push(file);
  }
  return files;
}

// Some commands discover built-in checks or themes by enumerating their
// own directories, even when all the implementations are static imports.
// Keep real file contents, without creating new dynamic imports. At most
// one variable path component is allowed, at the end of a known subfolder.
function listedSources(arg, dir, files) {
  let suffix,
    children = false;
  if (
    arg?.type === "TemplateLiteral" &&
    arg.expressions[0]?.name === "__dirname" &&
    arg.quasis[0].value.cooked === ""
  ) {
    if (
      arg.expressions.length === 2 &&
      arg.expressions[1].type === "Identifier" &&
      arg.quasis[2].value.cooked === ""
    )
      children = true;
    else if (arg.expressions.length !== 1) return;
    suffix = arg.quasis[1].value.cooked;
    if (children && !suffix?.endsWith("/")) return;
  } else if (arg?.operator === "+" && arg.left.name === "__dirname") {
    suffix = arg.right.value;
  } else if (
    ["join", "resolve"].includes(member(arg?.callee)) &&
    arg.arguments[0]?.name === "__dirname" &&
    arg.arguments
      .slice(1)
      .every((n) => typeof n.value === "string" && !n.value.startsWith("/"))
  ) {
    suffix =
      "/" +
      arg.arguments
        .slice(1)
        .map((n) => n.value)
        .join("/");
  }
  if (
    typeof suffix !== "string" ||
    !/^\/(?:[\w-]+\/)*[\w-]+\/?$/.test(suffix) ||
    suffix.split("/").includes("node_modules")
  )
    return;
  const base = path.join(dir, suffix);
  if (!fs.existsSync(base) || !fs.statSync(base).isDirectory()) return;
  const dirs = children
    ? fs
        .readdirSync(base, { withFileTypes: true })
        .filter(
          (item) =>
            item.isDirectory() &&
            /^[\w-]+$/.test(item.name) &&
            item.name !== "node_modules",
        )
        .map((item) => path.join(base, item.name))
    : [base];
  if (dirs.length > 32) return;
  for (const folder of dirs) {
    for (const item of fs.readdirSync(folder, { withFileTypes: true })) {
      if (item.isFile() && /^[\w.-]+\.[cm]?js$/.test(item.name))
        files.add(path.join(folder, item.name));
      if (files.size > 128) return;
    }
  }
}

// Published packages sometimes read a JS template as text, rather than
// import it. Only literal paths rooted at the requesting module are eligible.
exports.adjacentSources = (source, file, root, embedded) => {
  if (
    source.length > 512000 ||
    !source.includes("__dirname") ||
    (!source.includes("readFile") && !source.includes("readdir"))
  )
    return source;
  let tree;
  try {
    tree = parse(source, {
      ecmaVersion: "latest",
      sourceType: "module",
      allowHashBang: true,
      allowReturnOutsideFunction: true,
    });
  } catch {
    return source;
  }
  const dir = path.dirname(file);
  function locate(node) {
    let candidate;
    if (
      node?.type === "CallExpression" &&
      ["join", "resolve"].includes(member(node.callee)) &&
      node.arguments[0]?.name === "__dirname" &&
      node.arguments.slice(1).every((a) => typeof a.value === "string")
    ) {
      candidate = path.resolve(
        dir,
        ...node.arguments.slice(1).map((a) => a.value),
      );
    } else if (
      node?.type === "BinaryExpression" &&
      node.operator === "+" &&
      node.left.name === "__dirname" &&
      typeof node.right.value === "string" &&
      node.right.value.startsWith("/")
    ) {
      candidate = path.resolve(dir + node.right.value);
    }
    if (
      candidate &&
      candidate.startsWith(root + path.sep) &&
      /\.(?:[cm]?js|json)$/.test(candidate) &&
      fs.existsSync(candidate)
    )
      return candidate;
  }
  // Handle small helpers such as readTemplate(name) whose entire body
  // returns readFile(resolve(__dirname, name)). Only follow literal calls.
  const helpers = new Map(),
    paths = new Map(),
    redirects = [],
    calls = [];
  walk(tree, (n) => {
    if (
      n.type === "CallExpression" &&
      n.callee.name &&
      n.arguments.length === 1 &&
      typeof n.arguments[0].value === "string" &&
      /^(?:\.?\/)?(?:[\w-]+\/)*[\w.-]+\.[cm]?js$/.test(n.arguments[0].value)
    )
      calls.push(n);
    if (
      n.type !== "FunctionDeclaration" ||
      !n.id?.name ||
      n.params.length !== 1 ||
      !n.params[0].name ||
      n.body.body.length !== 1 ||
      n.body.body[0].type !== "ReturnStatement"
    )
      return;
    let read = n.body.body[0].argument;
    if (
      ["join", "resolve"].includes(member(read?.callee)) &&
      read.arguments.length === 2 &&
      read.arguments[0].name === "__dirname" &&
      read.arguments[1].name === n.params[0].name
    )
      paths.set(n.id.name, member(read.callee));
    if (member(read?.callee) === "toString") read = read.callee.object;
    if (read?.type === "AwaitExpression") read = read.argument;
    if (!["readFileSync", "readFile"].includes(member(read?.callee))) return;
    const target = read.arguments[0];
    if (
      target?.callee?.name &&
      target.arguments.length === 1 &&
      target.arguments[0].name === n.params[0].name
    )
      redirects.push([n.id.name, target.callee.name]);
    if (
      ["join", "resolve"].includes(member(target?.callee)) &&
      target.arguments.length === 2 &&
      target.arguments[0].name === "__dirname" &&
      target.arguments[1].name === n.params[0].name
    )
      helpers.set(n.id.name, member(target.callee));
  });
  for (const [name, pathName] of redirects)
    if (paths.has(pathName)) helpers.set(name, paths.get(pathName));
  const locals = new Map(),
    reads = [],
    files = new Set();
  walk(tree, (node) => {
    if (
      node.type === "CallExpression" &&
      ["readdir", "readdirSync"].includes(member(node.callee))
    )
      listedSources(node.arguments[0], dir, files);
    if (node.type === "VariableDeclarator" && node.id.name) {
      const name = node.id.name;
      locals.set(name, locals.has(name) ? undefined : locate(node.init));
    }
    if (
      node.type === "CallExpression" &&
      ["readFileSync", "readFile"].includes(member(node.callee))
    )
      reads.push(node.arguments[0]);
  });
  for (const call of calls) {
    if (!helpers.has(call.callee.name)) continue;
    const candidate = path[helpers.get(call.callee.name)](
      dir,
      call.arguments[0].value,
    );
    if (candidate.startsWith(root + path.sep) && fs.existsSync(candidate))
      files.add(candidate);
  }
  for (const arg of reads) {
    const name =
      arg?.type === "Identifier" ? locals.get(arg.name) : locate(arg);
    if (name) files.add(name);
  }
  if (!files.size) return source;
  register(files, root, embedded);
  return source;
};

// Follow literal path expressions from a resolved module to readFile(). Only
// files from the staged npm tree qualify. Never evaluate application code.
function dependencyFiles(ast, resolved, root, files) {
  const bindings = new Map(),
    reads = [];
  walk(ast, (n) => {
    if (n.type === "VariableDeclarator" && n.id.name) {
      const id = n.id.name;
      bindings.set(id, bindings.has(id) ? null : n.init);
    }
    if (
      n.type === "CallExpression" &&
      ["readFile", "readFileSync"].includes(member(n.callee))
    )
      reads.push(n.arguments[0]);
  });
  function locate(n, depth = 0) {
    if (!n || depth > 12) return;
    if (resolved.has(n)) return resolved.get(n);
    if (n.type === "Identifier") return locate(bindings.get(n.name), depth + 1);
    if (n.type !== "CallExpression") return;
    const method = member(n.callee),
      [head, ...tail] = n.arguments;
    if (!["dirname", "join", "resolve"].includes(method)) return;
    const start = locate(head, depth + 1);
    if (!start) return;
    if (method === "dirname" && !tail.length) return path.dirname(start);
    if (
      method !== "dirname" &&
      tail.every(
        (arg) => typeof arg.value === "string" && !path.isAbsolute(arg.value),
      )
    )
      return path.resolve(start, ...tail.map((arg) => arg.value));
  }
  for (const arg of reads) {
    const target = locate(arg);
    if (
      target &&
      target.startsWith(root + path.sep) &&
      /\.(?:[cm]?js|json|css|html?|svg|txt|xml|yaml|yml|hbs|md)$/i.test(
        target,
      ) &&
      fs.existsSync(target)
    )
      files.add(target);
  }
}

// Some CLIs use require.resolve() to find their own text resources or
// package directory. Resolve literal paths against the staged tree only.
exports.resolvedPaths = async (
  source,
  file,
  root,
  embedded,
  build,
  dynamicEntries = null,
) => {
  if (source.length > 512000 || !/\brequire\s*\.\s*resolve\s*\(/.test(source))
    return source;
  let ast;
  try {
    ast = parse(source, {
      ecmaVersion: "latest",
      sourceType: "module",
      allowHashBang: true,
      allowReturnOutsideFunction: true,
    });
  } catch {
    return source;
  }
  const pending = [],
    files = new Set(),
    changes = [];
  const cwd = path.dirname(file);
  walk(ast, (node) => {
    const list = mappedFiles(node, cwd, root);
    if (list) {
      for (const f of list) files.add(f);
      changes.push({ node, name: list.map((f) => virtualFile(root, f)) });
    }
    if (
      node.type === "CallExpression" &&
      node.callee.object?.name === "require" &&
      node.callee.property?.name === "resolve" &&
      node.arguments.length === 1 &&
      typeof node.arguments[0]?.value === "string"
    )
      pending.push(node);
  });
  if (pending.length > 64 || changes.length > 16) return source;
  const resolved = new Map();
  for (const node of pending) {
    const spec = node.arguments[0].value,
      relative = spec.startsWith(".");
    if (
      !/^(?:@?[\w.-]+\/)*[\w.-]+\/?$/.test(spec) ||
      (!relative && spec.includes(".."))
    )
      continue;
    if (relative && !path.resolve(cwd, spec).startsWith(root + path.sep))
      continue;
    const item = await build.resolve(spec, {
      kind: "require-call",
      importer: file,
      resolveDir: cwd,
      pluginData: { checking: true },
    });
    if (
      item.errors.length ||
      item.external ||
      !item.path.startsWith(root + path.sep)
    )
      continue;
    // A runner may pass a resolved module path to a separate filesystem
    // resolver. In trusted projects, keep these named dependencies visible
    // in the same bounded virtual source set as package-local fragments.
    if (
      (relative ||
        dynamicEntries ||
        (spec.endsWith(".json") && !spec.endsWith("/package.json"))) &&
      /\.(?:[cm]?js|json)$/.test(item.path)
    )
      files.add(item.path);
    resolved.set(node, item.path);
    changes.push({ node, name: virtualFile(root, item.path) });
  }
  if (resolved.size && dynamicEntries)
    require("./runtime-graph.cjs").record(ast, resolved, dynamicEntries);
  if (resolved.size && source.includes("readFile"))
    dependencyFiles(ast, resolved, root, files);
  if (!changes.length) return source;
  if (files.size && !register(files, root, embedded)) return source;
  for (const { node, name } of changes.sort(
    (a, b) => b.node.start - a.node.start,
  ))
    source =
      source.slice(0, node.start) +
      JSON.stringify(name) +
      source.slice(node.end);
  return source;
};

// A number of Node CLIs ship a V8 cache launcher alongside ordinary JS.
// Accept just the known cache-only wrapper, ignoring host bytecode entirely.
// Reuse the wrapper's virtual filename and folder for the actual JS module.
exports.cachedSource = (source, file) => {
  if (
    source.length > 2048 ||
    !source.includes("createCachedData()") ||
    !/^[\w.-]+\.js$/.test(path.basename(file))
  )
    return source;
  const signature = [
    "const { readFileSync, writeFileSync } = require('fs'), { Script } = require('vm'), { wrap } = require('module');",
    "const basename = __dirname + '/" + path.basename(file) + "';",
    "const source = readFileSync(basename + '.cache.js', 'utf-8');",
    "const cachedData = !process.pkg && require('process').platform !== 'win32' && readFileSync(basename + '.cache');",
    "const scriptOpts = { filename: basename + '.cache.js', columnOffset: -62 }",
    "const script = new Script(wrap(source), cachedData ? Object.assign({ cachedData }, scriptOpts) : scriptOpts);",
    "(script.runInThisContext())(exports, require, module, __filename, __dirname);",
    "if (cachedData) process.on('exit', () => { try { writeFileSync(basename + '.cache', script.createCachedData()); } catch(e) {} });",
  ].join("\n");
  if (
    source
      .replace(/^#![^\n]*\n/, "")
      .trim()
      .replaceAll("\r\n", "\n") !== signature
  )
    return source;
  const code = file + ".cache.js";
  if (!fs.existsSync(code) || !fs.statSync(code).isFile()) return source;
  return fs.readFileSync(code, "utf8");
};

// Loaders sometimes hide a literal virtual module path from a bundler
// inside eval('__dirname + "/path.js"'). Resolve only adjacent published
// JS files. Ignore arbitrary expressions, input files, and missing modules.
exports.loaderPaths = (source, file, root, shared, embedded) => {
  if (
    source.length > 6 << 20 ||
    !/eval\(\s*["'](?:require\()?__dirname\s*\+/.test(source)
  )
    return source;
  let tree;
  try {
    tree = parse(source, {
      ecmaVersion: "latest",
      allowHashBang: true,
      allowReturnOutsideFunction: true,
    });
  } catch {
    return source;
  }
  const edits = [],
    files = new Set(),
    links = new Set();
  walk(tree, (n) => {
    if (
      n.type !== "CallExpression" ||
      n.callee.name !== "eval" ||
      n.arguments.length !== 1 ||
      typeof n.arguments[0].value !== "string"
    )
      return;
    const call = /^require\(([^()]*)\)$/.exec(n.arguments[0].value);
    const match =
      /^__dirname\s*\+\s*(["'])((?:\/[\w-]+)*\/[\w.-]+\.c?js)\1$/.exec(
        call ? call[1] : n.arguments[0].value,
      );
    if (!match) return;
    const item = path.join(path.dirname(file), match[2]);
    if (
      !item.startsWith(root + path.sep) ||
      !fs.existsSync(item) ||
      !fs.statSync(item).isFile()
    )
      return;
    edits.push({
      start: n.start,
      end: n.end,
      code: call
        ? "require(" + JSON.stringify("." + match[2]) + ")"
        : JSON.stringify(virtualFile(root, item)),
    });
    files.add(item);
    links.add("." + match[2]);
  });
  if (!files.size || edits.length > 64 || !register(files, root, embedded))
    return source;
  shared.push(...links);
  for (const { start, end, code } of edits.sort((a, b) => b.start - a.start))
    source = source.slice(0, start) + code + source.slice(end);
  return source;
};

// Resolve literal lazy imports, fallback CLI modules and numbered Webpack chunks.
// Defer execution until the actual require happens.
exports.finiteRequires = (source, file, root) => {
  if (source.length > 512000 || !source.includes("require")) return source;
  const self = source.includes("require.cache[");
  const split =
    source.includes(".u(") && /require\s*\(\s*["']\.\/["']\s*\+/.test(source);
  const lazy =
    /require\s*\(\s*["'][\w@./-]+["']\s*\)\s*\(\s*require\s*\)/.test(source) &&
    !/\brequire\s*=/.test(source);
  const fallback =
    /\bcatch\b/.test(source) &&
    /\brequire\s*\(\s*[\w$]+\s*\)/.test(source) &&
    /=\s*["']\.\.?\/[\w./-]+\.c?js["']/.test(source);
  const choice = /\brequire\s*\([^()]{1,128}(?:\|\||\?\?)\s*['"]\.\.?\//.test(
    source,
  );
  const local =
    !split &&
    (/require\s*\(\s*["'`][.]{1,2}\/[\w./-]+\/["']\s*\+/.test(source) ||
      /`\.{1,2}\/[^\n`]+\/\$\{/.test(source) ||
      (source.includes("__dirname") &&
        /require\s*\(\s*[\w$]+\s*\)/.test(source)));
  if (!(self || split || lazy || fallback || choice || local)) return source;
  let ast;
  try {
    ast = parse(source, {
      ecmaVersion: "latest",
      sourceType: "module",
      allowHashBang: true,
      allowReturnOutsideFunction: true,
    });
  } catch {
    return source;
  }
  const changes = [];
  if (local) localChoices(ast, file, root, changes);
  const loaders = new Map(),
    defaults = new Map(),
    literals = new Set(),
    requests = [];
  const resolver = (node, names) => {
    if (!names.size || names.size > 64) return;
    const cases = [...names]
      .sort()
      .map((n) => JSON.stringify(n))
      .map((x) => "case " + x + ":return require(" + x + ");")
      .join("");
    changes.push({
      start: node.start,
      end: node.end,
      code: "(key=>{switch(key){" + cases + "}return require(key)})",
    });
  };
  for (const item of ast.body) {
    if (lazy)
      for (const { init, id } of item.declarations || []) {
        if (
          id.name &&
          init?.callee?.callee?.name === "require" &&
          init.arguments.length === 1 &&
          init.arguments[0].name === "require"
        )
          loaders.set(id.name, { arg: init.arguments[0], names: new Set() });
      }
    if (fallback && item.type === "TryStatement") {
      for (const stmt of item.handler?.body.body || []) {
        const expr = stmt.expression,
          spec = expr?.right?.value;
        if (
          expr?.operator === "=" &&
          expr.left.name &&
          typeof spec === "string" &&
          /^\.\.?\/[\w./-]+\.c?js$/.test(spec) &&
          path.resolve(path.dirname(file), spec).startsWith(root + path.sep)
        )
          defaults.set(expr.left.name, spec);
      }
    }
  }
  let chunks;
  walk(ast, (n) => {
    if (
      self &&
      n.type === "MemberExpression" &&
      n.computed &&
      n.object.object?.name === "require" &&
      n.object.property?.name === "cache" &&
      n.property.callee?.name === "eval" &&
      n.property.arguments.length === 1 &&
      n.property.arguments[0].value === "__filename"
    ) {
      changes.push({ start: n.start, end: n.end, code: "module" });
    }
    if (n.type !== "CallExpression" || n.arguments.length !== 1) return;
    const arg = n.arguments[0],
      name = n.callee.name;
    if (
      loaders.has(name) &&
      typeof arg.value === "string" &&
      /^@?[\w-]+(?:\/[\w.-]+)*$/.test(arg.value)
    )
      loaders.get(name).names.add(arg.value);
    if (name !== "require") return;
    if (typeof arg.value === "string") literals.add(arg.value);
    if (defaults.has(arg.name)) requests.push(n);
    if (
      choice &&
      ["||", "??"].includes(arg.operator) &&
      typeof arg.right?.value === "string" &&
      /^\.\.?\/[\w./-]+$/.test(arg.right.value)
    ) {
      const target = path.resolve(path.dirname(file), arg.right.value);
      if (
        target.startsWith(root + path.sep) &&
        ["", ".js", ".cjs", "/index.js"].some(
          (ext) =>
            fs.existsSync(target + ext) && fs.statSync(target + ext).isFile(),
        )
      )
        resolver(n.callee, new Set([arg.right.value]));
    }
    if (
      split &&
      arg.operator === "+" &&
      arg.left.value === "./" &&
      arg.right.callee?.property?.name === "u" &&
      arg.right.arguments?.length === 1
    ) {
      if (!chunks) {
        const dir = path.dirname(file);
        chunks = new Set();
        for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
          if (
            !entry.isFile() ||
            !/^[\w.-]+\.js$/.test(entry.name) ||
            entry.name === path.basename(file)
          )
            continue;
          const fd = fs.openSync(path.join(dir, entry.name), "r");
          try {
            const first = Buffer.alloc(512);
            fs.readSync(fd, first);
            if (
              /\bexports\.ids\s*=\s*\[[^\]]+\]\s*[,;]\s*exports\.modules\s*=/.test(
                first.toString(),
              )
            )
              chunks.add("./" + entry.name);
          } finally {
            fs.closeSync(fd);
          }
          if (chunks.size > 64) break;
        }
      }
      resolver(n.callee, chunks);
    }
  });
  for (const n of requests) {
    const spec = defaults.get(n.arguments[0].name);
    if (literals.has(spec)) resolver(n.callee, new Set([spec]));
  }
  for (const { arg, names } of loaders.values()) resolver(arg, names);
  if (changes.length > 64) return source;
  for (const { start, end, code } of changes.sort((a, b) => b.start - a.start))
    source = source.slice(0, start) + code + source.slice(end);
  return source;
};

// Some CommonJS commands resolve built-ins relative to their own directory,
// or use a registry of siblings (parsers, lint rules). Index the *compiled*
// modules, never their source. Preserve the actual path computation, and
// leave the result lazy until a command requests that exact virtual file.
exports.pluginPaths = (source, file, root, embedded) => {
  if (
    source.length > 512000 ||
    !source.includes("__dirname") ||
    !/\brequire\s*(?:\.resolve\s*)?\(\s*[^'"\s]/.test(source) ||
    !/\.(join|resolve)\s*\(/.test(source)
  )
    return [];
  let program;
  try {
    program = parse(source, {
      ecmaVersion: "latest",
      sourceType: "module",
      allowHashBang: true,
      allowReturnOutsideFunction: true,
    });
  } catch {
    return [];
  }
  const calls = [],
    paths = new Set(),
    roots = new Set();
  for (const node of program.body) {
    if (
      node.type === "ImportDeclaration" &&
      /^(?:node:)?path$/.test(node.source.value)
    )
      for (const binding of node.specifiers) paths.add(binding.local.name);
    for (const { id, init } of node.declarations || []) {
      if (!id.name || !init) continue;
      const request =
        init.callee?.name === "require" ? init : init.arguments?.[0];
      if (
        request?.callee?.name === "require" &&
        /^(?:node:)?path$/.test(request.arguments[0]?.value)
      )
        paths.add(id.name);
    }
  }
  if (!paths.size) return [];
  const join = (n) =>
    n?.type === "CallExpression" &&
    ["join", "resolve"].includes(n.callee.property?.name) &&
    paths.has(
      n.callee.object.name ||
        (n.callee.object.property?.name === "default" &&
          n.callee.object.object?.name),
    );
  const leaf = (x) =>
    typeof x === "string" &&
    /^(?:[\w-]+\/)*[\w.-]+$/.test(x) &&
    x !== "." &&
    x !== "..";
  const relative = (x) =>
    typeof x === "string" && /^(?:(?:\.\.?|[\w-]+)\/)*[\w.-]+$/.test(x);
  const base = path.dirname(file),
    files = new Set(),
    directories = new Set();
  // A nested package can only register its own files, even if an importer
  // spells a path with "../". npm extraction rejects symbolic links.
  const local = withinPackage(root, file);
  walk(program, (n) => {
    if (n.type !== "CallExpression") return;
    calls.push(n);
    if (
      join(n) &&
      n.arguments.length === 2 &&
      n.arguments[0]?.name === "__dirname" &&
      leaf(n.arguments[1]?.value)
    )
      roots.add(n.arguments[1].value);
  });
  const byName = calls.some(
    (c) => c.callee.name === "require" && c.arguments[0]?.name,
  );
  const checksFiles =
    byName &&
    calls.some((c) => member(c.callee) === "existsSync") &&
    calls.some(
      (c) =>
        c.callee.object?.name === "require" &&
        c.callee.property?.name === "resolve" &&
        c.arguments[0]?.name,
    );
  if (checksFiles) for (const d of roots) directories.add(d);
  for (const n of calls) {
    const arg = n.arguments[0];
    if (n.arguments.length !== 1 || !join(arg)) continue;
    const [a, ...rest] = arg.arguments;
    if (n.callee.name === "require" && a?.name === "__dirname" && rest.length) {
      if (rest.every((p) => relative(p.value))) {
        const target = path.resolve(base, ...rest.map((p) => p.value));
        for (const ext of ["", ".js", ".cjs", "/index.js"]) {
          const f = target + ext;
          if (
            local(f) &&
            /\.[cm]?js$/.test(f) &&
            fs.existsSync(f) &&
            fs.statSync(f).isFile()
          ) {
            files.add(f);
            break;
          }
        }
      } else if (rest.length === 2 && rest[1].name) {
        // A named function receives the directory from literal call sites.
        // Only match the parameter containing the actual require().
        const key = rest[0];
        if (leaf(key.value)) directories.add(key.value);
        else if (key.name) {
          const fn = program.body.find(
            (x) =>
              x.type === "FunctionDeclaration" &&
              x.start < n.start &&
              x.end > n.end,
          );
          const index = fn?.params.findIndex((p) => p.name === key.name);
          if (index >= 0 && fn.id?.name)
            for (const call of calls) {
              const dir = call.arguments[index]?.value;
              if (call.callee.name === fn.id.name && leaf(dir))
                directories.add(dir);
            }
        }
      }
    } else if (
      n.callee.object?.name === "require" &&
      n.callee.property?.name === "resolve" &&
      a?.name &&
      rest.length === 1 &&
      rest[0].name &&
      byName
    ) {
      for (const dir of roots) directories.add(dir);
    }
  }
  if (directories.size > 8) return [];
  for (const dir of directories) {
    const folder = path.resolve(base, dir);
    if (
      !local(folder) ||
      !fs.existsSync(folder) ||
      !fs.statSync(folder).isDirectory()
    )
      continue;
    for (const entry of fs.readdirSync(folder, { withFileTypes: true })) {
      if (entry.isFile() && segment.test(entry.name))
        files.add(path.join(folder, entry.name));
      else if (
        entry.isDirectory() &&
        entry.name !== "node_modules" &&
        /^[\w-]+$/.test(entry.name)
      ) {
        const target = path.join(folder, entry.name, "index.js");
        if (fs.existsSync(target) && fs.statSync(target).isFile())
          files.add(target);
      }
      if (files.size > 192) return [];
    }
  }
  files.delete(file);
  if (files.size > 192) return [];
  if (checksFiles && !register(files, root, embedded)) return [];
  let bytes = 0;
  const links = [];
  for (const f of [...files].sort()) {
    bytes += fs.statSync(f).size;
    if (bytes > 2 << 20) return [];
    const spec = JSON.stringify(
      "./" + path.relative(base, f).split(path.sep).join("/"),
    );
    const name = JSON.stringify(virtualFile(root, f));
    links.push(
      "globalThis.registerLinked(" +
        name +
        "," +
        name +
        ",()=>require(" +
        spec +
        "));",
    );
  }
  return links;
};

exports.localImports = (source, file, root, embedded) => {
  if (
    source.length > 512000 ||
    (!source.includes("__dirname") && !source.includes("__filename")) ||
    !/\brequire\s*\(\s*[^'"\s]/.test(source) ||
    source.includes("__loadBundledSource")
  )
    return source;
  let ast;
  try {
    ast = parse(source, {
      ecmaVersion: "latest",
      sourceType: "module",
      allowHashBang: true,
      allowReturnOutsideFunction: true,
    });
  } catch {
    return source;
  }
  const dirs = new Set(),
    globs = new Set(),
    listed = new Set(),
    bindings = new Map(),
    requests = [],
    files = new Set();
  const cwd = path.dirname(file);
  walk(ast, (n) => {
    // A directory may be assigned to a variable, enumerated, and only
    // later used to load one of its files by absolute path.
    if (
      n.type === "VariableDeclarator" &&
      n.id.name &&
      n.init?.arguments?.length === 2 &&
      ["join", "resolve"].includes(member(n.init.callee)) &&
      n.init.arguments[0].name === "__dirname"
    ) {
      const leaf = n.init.arguments[1];
      const name =
        leaf.type === "TemplateLiteral" && !leaf.expressions.length
          ? leaf.quasis[0].value.cooked
          : leaf.value;
      if (typeof name === "string" && /^(?:[\w-]+\/)*[\w-]+$/.test(name))
        bindings.set(n.id.name, bindings.has(n.id.name) ? null : name);
    }
    if (n.type !== "CallExpression") return;
    const [a, b] = n.arguments;
    const op = member(n.callee);
    if (op === "readdirSync" && a?.name) listed.add(a.name);
    if (
      ["join", "resolve"].includes(op) &&
      (a?.name === "__dirname" ||
        (member(a?.callee) === "dirname" &&
          (a.arguments[0]?.name === "__filename" ||
            (member(a.arguments[0]?.callee) === "realpathSync" &&
              a.arguments[0].arguments[0]?.name === "__filename")))) &&
      n.arguments.length === 2 &&
      typeof b?.value === "string" &&
      folders.test(b.value)
    )
      dirs.add(b.value);
    if (
      ["join", "resolve"].includes(op) &&
      a?.name === "__dirname" &&
      n.arguments.length === 2 &&
      typeof b?.value === "string" &&
      b.value.endsWith("/*.js") &&
      folders.test(b.value.slice(0, -5))
    )
      globs.add(b.value.slice(0, -5));
    if (
      op === "readdirSync" &&
      a?.operator === "+" &&
      a.left.name === "__dirname" &&
      typeof a.right.value === "string" &&
      /^\/(?:[\w-]+\/)*[\w-]+\/?$/.test(a.right.value)
    )
      globs.add("." + a.right.value);
    if (
      ["globSync", "sync", "glob"].includes(op) &&
      typeof a?.value === "string" &&
      a.value.endsWith("/*.js") &&
      folders.test(a.value.slice(0, -5)) &&
      b?.properties?.some(
        (p) => p.key?.name === "cwd" && p.value?.name === "__dirname",
      )
    )
      globs.add(a.value.slice(0, -5));
    if (n.callee.name === "require" && a && a.type !== "Literal")
      requests.push(n);
  });
  if (!requests.length) return source;
  let enumerated = false;
  for (const variable of listed) {
    if (bindings.get(variable)) {
      enumerated = true;
      globs.add(bindings.get(variable));
    }
  }
  const inside = withinPackage(root, file);
  for (const d of globs) {
    const dir = path.resolve(cwd, d);
    if (!inside(dir) || !fs.existsSync(dir) || !fs.statSync(dir).isDirectory())
      continue;
    for (const leaf of fs.readdirSync(dir).sort()) {
      if (segment.test(leaf)) files.add(path.join(dir, leaf));
    }
  }
  // Some bin scripts search a list of package directories and append a fixed
  // module suffix to the selected directory.
  for (const n of requests) {
    const arg = n.arguments[0];
    const suffix = arg.right?.value;
    if (
      arg.operator !== "+" ||
      typeof suffix !== "string" ||
      !/^\/?[\w-]+(?:\.[cm]?js)?$/.test(suffix)
    )
      continue;
    for (const d of dirs) {
      if (!suffix.startsWith("/") && !d.endsWith("/")) continue;
      const target = path.resolve(
        cwd,
        d + suffix + (suffix.endsWith("js") ? "" : ".js"),
      );
      if (inside(target) && fs.existsSync(target)) files.add(target);
    }
  }
  if (!files.size || files.size > (enumerated ? 192 : 64)) return source;
  if (!register(files, root, embedded)) return source;
  const routes = [];
  for (const f of files) {
    const name = virtualFile(root, f);
    const spec = "./" + path.relative(cwd, f).split(path.sep).join("/");
    routes.push(
      "case " +
        JSON.stringify(spec) +
        ":case " +
        JSON.stringify(spec.replace(/\.js$/, "")) +
        ":case " +
        JSON.stringify(name) +
        ":case " +
        JSON.stringify(name.replace(/\.js$/, "")) +
        ":return require(" +
        JSON.stringify(spec) +
        ");",
    );
  }
  for (const item of requests.sort((a, b) => b.callee.start - a.callee.start))
    source =
      source.slice(0, item.callee.start) +
      "__loadBundledSource" +
      source.slice(item.callee.end);
  const start = ast.body.find((n) => !n.directive)?.start ?? 0;
  const bridge =
    "function __loadBundledSource(name){switch(name){" +
    routes.join("") +
    "}return require(name)}\n";
  return source.slice(0, start) + bridge + source.slice(start);
};

// A CLI can choose an ESM formatter by building a filename under __dirname,
// then importing its file URL. A browser cannot import that virtual URL.
// Enumerate only literal sibling folders with one variable filename, and
// route the corresponding URL through ordinary static imports.
exports.fileImports = (source, file, root, targets, embedded) => {
  if (
    source.length > 512000 ||
    (!targets && !source.includes("__dirname")) ||
    !source.includes("pathToFileURL") ||
    !source.includes("import(")
  )
    return source;
  let program;
  try {
    program = parse(source, {
      ecmaVersion: "latest",
      sourceType: "module",
      allowReturnOutsideFunction: true,
      allowHashBang: true,
    });
  } catch {
    return source;
  }
  const cwd = path.dirname(file),
    files = new Set(targets),
    calls = [],
    urls = new Set();
  if (targets) {
    if (source.includes("realpath") && source.includes("import.meta.url")) {
      register(new Set([file]), root, embedded);
    }
    walk(program, (node) => {
      if (node.type !== "VariableDeclarator" || !node.id.name) return;
      const init =
        member(node.init?.callee) === "toString"
          ? node.init.callee.object
          : node.init;
      if (member(init?.callee) === "pathToFileURL") urls.add(node.id.name);
    });
  }
  walk(program, (node) => {
    if (
      node.type === "ImportExpression" &&
      (member(node.source.callee) === "pathToFileURL" ||
        urls.has(node.source.name))
    )
      calls.push(node);
    if (
      node.type !== "CallExpression" ||
      !["join", "resolve"].includes(member(node.callee)) ||
      node.arguments[0]?.name !== "__dirname" ||
      node.arguments.length < 3
    )
      return;
    const last = node.arguments.at(-1);
    if (
      last.type !== "TemplateLiteral" ||
      last.expressions.length !== 1 ||
      last.quasis[0].value.cooked !== "" ||
      !/^\.[cm]?js$/.test(last.quasis[1].value.cooked)
    )
      return;
    const parts = node.arguments.slice(1, -1).map((item) => item.value);
    if (parts.some((part) => typeof part !== "string" || !folders.test(part)))
      return;
    const dir = path.resolve(cwd, ...parts);
    if (
      !dir.startsWith(root + path.sep) ||
      !fs.existsSync(dir) ||
      !fs.statSync(dir).isDirectory()
    )
      return;
    for (const leaf of fs.readdirSync(dir).sort()) {
      if (
        /^[\w-]+\.[cm]?js$/.test(leaf) &&
        leaf.endsWith(last.quasis[1].value.cooked)
      )
        files.add(path.join(dir, leaf));
    }
  });
  if (!files.size || !calls.length || files.size > 48 || calls.length > 8)
    return source;
  const routes = [];
  for (const candidate of files) {
    const virtual = virtualFile(root, candidate);
    const spec = "./" + path.relative(cwd, candidate).split(path.sep).join("/");
    routes.push(
      "case " +
        JSON.stringify(virtual) +
        ":return import(" +
        JSON.stringify(spec) +
        ");",
    );
  }
  for (const node of calls.sort((a, b) => b.start - a.start)) {
    const arg = source.slice(node.source.start, node.source.end);
    const code =
      "(url=>{switch(decodeURIComponent(new URL(url).pathname)){" +
      routes.join("") +
      "}return Promise.reject(Error('Module not bundled: '+url))})(" +
      arg +
      ")";
    source = source.slice(0, node.start) + code + source.slice(node.end);
  }
  return source;
};

// Select a reporter/backend via a literal Map and a local fallback.
// Retain the original lookup and statically import only the chosen value.
exports.mappedImports = (source, file, root) => {
  if (
    source.length > 512000 ||
    !source.includes("new Map") ||
    !source.includes("import(") ||
    !source.includes(".get(")
  )
    return source;
  let ast;
  try {
    ast = parse(source, {
      ecmaVersion: "latest",
      sourceType: "module",
      allowHashBang: true,
    });
  } catch {
    return source;
  }
  const folder = path.dirname(file);
  const local = (p) => {
    if (typeof p !== "string" || !/^\.\/(?:[\w-]+\/)*[\w.-]+\.[cm]?js$/.test(p))
      return false;
    const target = path.resolve(folder, p);
    return (
      target.startsWith(root + path.sep) &&
      !p.includes("node_modules/") &&
      fs.existsSync(target) &&
      fs.statSync(target).isFile()
    );
  };
  const maps = new Map(),
    bindings = new Map(),
    calls = [],
    edits = [];
  for (const stmt of ast.body)
    for (const { id, init } of stmt.declarations || []) {
      if (
        stmt.kind !== "const" ||
        !id.name ||
        init?.type !== "NewExpression" ||
        init.callee.name !== "Map" ||
        init.arguments.length !== 1
      )
        continue;
      const list = init.arguments[0]?.elements;
      if (
        !list?.length ||
        list.length > 48 ||
        list.some(
          (row) =>
            row?.elements?.length !== 2 || !local(row.elements[1]?.value),
        )
      )
        continue;
      maps.set(
        id.name,
        list.map((row) => row.elements[1].value),
      );
    }
  if (!maps.size) return source;
  walk(ast, (n) => {
    if (n.type === "VariableDeclarator" && n.id.name)
      bindings.set(n.id.name, bindings.has(n.id.name) ? null : n.init);
    if (n.type === "ImportExpression" && !n.options && n.source.name)
      calls.push(n);
  });
  if (calls.length > 12) return source;
  for (const n of calls) {
    let value = bindings.get(n.source.name),
      fallback;
    if (
      value?.type === "LogicalExpression" &&
      ["??", "||"].includes(value.operator) &&
      local(value.right.value)
    ) {
      fallback = value.right.value;
      value = value.left;
    }
    if (
      value?.callee?.property?.name !== "get" ||
      !maps.has(value.callee.object.name)
    )
      continue;
    const specs = new Set(maps.get(value.callee.object.name));
    if (fallback) specs.add(fallback);
    const choices = [...specs]
      .sort()
      .map((p) => JSON.stringify(p))
      .map((s) => "case " + s + ":return import(" + s + ");")
      .join("");
    const code =
      "((p)=>{switch(p){" +
      choices +
      "}return Promise.reject(Error('Unknown module: '+p))})(" +
      n.source.name +
      ")";
    edits.push({ start: n.start, end: n.end, code });
  }
  for (const { start, end, code } of edits.sort((a, b) => b.start - a.start))
    source = source.slice(0, start) + code + source.slice(end);
  return source;
};

// ESM tools commonly bind a private require with createRequire(import.meta.url).
// Recover literal imports relative to this exact module. Do not touch a
// factory based on user input, a workspace path or a shadowed binding.
exports.boundImports = (source) => {
  if (
    source.length > 4 << 20 ||
    !source.includes("createRequire") ||
    !source.includes("import.meta")
  )
    return source;
  let ast;
  try {
    ast = parse(source, {
      ecmaVersion: "latest",
      sourceType: "module",
      allowHashBang: true,
    });
  } catch {
    return source;
  }
  const factories = new Set(),
    roots = new Map(),
    blocked = new Set();
  for (const stmt of ast.body) {
    if (
      stmt.type !== "ImportDeclaration" ||
      !["node:module", "module"].includes(stmt.source.value)
    )
      continue;
    for (const item of stmt.specifiers)
      if (item.imported?.name === "createRequire")
        factories.add(item.local.name);
  }
  if (!factories.size) return source;
  for (const stmt of ast.body) {
    if (stmt.type !== "VariableDeclaration") continue;
    for (const { id, init } of stmt.declarations) {
      if (
        !id.name ||
        init?.type !== "CallExpression" ||
        !factories.has(init.callee.name) ||
        init.arguments.length !== 1
      )
        continue;
      const url = init.arguments[0];
      if (
        url.type === "MemberExpression" &&
        !url.computed &&
        url.property.name === "url" &&
        url.object.type === "MetaProperty" &&
        url.object.meta.name === "import" &&
        url.object.property.name === "meta"
      )
        roots.set(id.name, id);
    }
  }
  // "const require = createRequire(import.meta.url)" shadows esbuild's
  // own require. When *every* use is a literal call, free that binding.
  // Keep the factory and its side effects, including inside a function.
  if (!source.includes("__boundNodeRequire")) {
    const names = new Set(),
      direct = new Set(),
      bindings = [];
    walk(ast, (n) => {
      if (n.type === "Identifier" && n.name === "require") names.add(n);
      if (
        n.type === "VariableDeclarator" &&
        n.id.name === "require" &&
        n.init?.type === "CallExpression" &&
        factories.has(n.init.callee.name) &&
        n.init.arguments.length === 1 &&
        source.slice(n.init.arguments[0].start, n.init.arguments[0].end) ===
          "import.meta.url"
      )
        bindings.push(n.id);
      if (
        n.type === "CallExpression" &&
        n.callee.name === "require" &&
        n.arguments.length === 1 &&
        !n.optional &&
        typeof n.arguments[0].value === "string" &&
        /^(?:node:)?(?:@?[\w.-]+\/)*[\w.-]+$/.test(n.arguments[0].value)
      )
        direct.add(n.callee);
    });
    if (
      bindings.length === 1 &&
      direct.size &&
      direct.size + 1 === names.size
    ) {
      const id = bindings[0];
      return (
        source.slice(0, id.start) + "__boundNodeRequire" + source.slice(id.end)
      );
    }
  }
  if (!roots.size) return source;
  const block = (node) => {
    if (!node) return;
    if (node.type === "Identifier" && roots.get(node.name) !== node)
      blocked.add(node.name);
    if (node.type === "RestElement") block(node.argument);
    if (node.type === "AssignmentPattern") block(node.left);
    if (node.type === "ArrayPattern") node.elements.forEach(block);
    if (node.type === "ObjectPattern")
      node.properties.forEach((p) => block(p.value || p.argument));
  };
  const edits = [];
  walk(ast, (n) => {
    if (
      n.type === "VariableDeclarator" ||
      /^(?:Function|Class)(?:Expression|Declaration)$/.test(n.type)
    )
      block(n.id);
    else if (n.type === "CatchClause") block(n.param);
    else if (
      n.type === "AssignmentExpression" ||
      n.type === "AssignmentPattern"
    )
      block(n.left);
    else if (n.type.startsWith("Import") && n.local) block(n.local);
    if (n.params) n.params.forEach(block);
    if (n.type !== "CallExpression" || n.arguments.length !== 1 || n.optional)
      return;
    const spec = n.arguments[0].value;
    if (
      typeof spec !== "string" ||
      !/^(?:node:)?(?:@?[\w.-]+\/)*[\w.-]+$/.test(spec)
    )
      return;
    const fn = n.callee;
    const ref =
      fn.type === "MemberExpression" &&
      !fn.computed &&
      fn.property.name === "resolve"
        ? fn.object
        : fn;
    if (ref.type === "Identifier" && roots.has(ref.name)) edits.push(ref);
  });
  if (blocked.has("require") || edits.length > 128) return source;
  for (const ref of edits.sort((a, b) => b.start - a.start)) {
    if (!blocked.has(ref.name))
      source = source.slice(0, ref.start) + "require" + source.slice(ref.end);
  }
  return source;
};

// Requizzle's path-only loader is a declaration of extra lookup directories.
// Link that bounded, literal form up front, without patching Node on the host.
exports.lookupRoots = (source, file, root) => {
  if (source.length > 65536 || !source.includes("requizzle")) return;
  let ast;
  try {
    ast = parse(source, {
      ecmaVersion: "latest",
      sourceType: "script",
      allowHashBang: true,
    });
  } catch {
    return;
  }
  const matches = [];
  walk(ast, (stmt) => {
    if (
      stmt.type !== "ExpressionStatement" ||
      stmt.expression.type !== "AssignmentExpression"
    )
      return;
    const { left, operator, right } = stmt.expression;
    if (
      left.name !== "require" ||
      operator !== "=" ||
      right.type !== "CallExpression" ||
      right.arguments.length !== 1
    )
      return;
    const factory = right.callee;
    if (
      factory.type !== "CallExpression" ||
      factory.callee.name !== "require" ||
      factory.arguments.length !== 1 ||
      factory.arguments[0].value !== "requizzle"
    )
      return;
    const obj = right.arguments[0];
    const literal = (data, keys) =>
      data?.type === "ObjectExpression" &&
      data.properties.every(
        (p) =>
          p.type === "Property" &&
          !p.computed &&
          p.kind === "init" &&
          keys.includes(p.key.name),
      );
    if (!literal(obj, ["requirePaths", "infect"])) return;
    const options = Object.fromEntries(
      obj.properties.map((p) => [p.key.name, p.value]),
    );
    if (
      options.infect?.value !== true ||
      !literal(options.requirePaths, ["before", "after"])
    )
      return;
    const paths = [],
      before = [];
    for (const prop of options.requirePaths.properties) {
      if (prop.value.type !== "ArrayExpression") return;
      for (const call of prop.value.elements) {
        if (
          call?.type !== "CallExpression" ||
          call.callee.object?.name !== "path" ||
          call.callee.property?.name !== "join" ||
          call.arguments[0]?.name !== "__dirname" ||
          call.arguments.length !== 2
        )
          return;
        const rel = call.arguments[1].value;
        if (typeof rel !== "string" || !/^[\w-]+(?:\/[\w-]+)*$/.test(rel))
          return;
        const dir = path.resolve(path.dirname(file), rel);
        // A dependency's own node_modules may be absent after hoisting.
        // Node's normal ancestor lookup already handles this directory.
        if (rel === "node_modules" && !fs.existsSync(dir)) continue;
        if (
          !dir.startsWith(root + path.sep) ||
          paths.length >= 8 ||
          !fs.existsSync(dir) ||
          !fs.statSync(dir).isDirectory()
        )
          return;
        paths.push(dir);
        if (prop.key.name === "before") before.push(dir);
      }
    }
    if (paths.length)
      matches.push({
        paths,
        before,
        source: source.slice(0, stmt.start) + ";" + source.slice(stmt.end),
      });
  });
  if (matches.length === 1) return matches[0];
};
