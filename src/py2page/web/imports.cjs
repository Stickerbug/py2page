// Resolve finite, package-local plugin sets. A glob may be read at runtime to
// pick a formatter or backend, but all candidate code is bundled statically.
// Never enumerate the builder's node_modules or expose paths outside the tarball.
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const { parse } = require("./parser.cjs");
const { walk } = require("./inspect.cjs");

const segment = /^[\w-]+\.(?:c?js)$/;
const folders = /^(?:(?:\.\.?|[\w-]+)\/)*[\w-]*$/;
const member = (n) => n?.property?.name || n?.name || n?.expressions?.at(-1)?.property?.name;

function virtualFile(root, file) {
  return "/app/" + path.relative(root, file).split(path.sep).join("/");
}

// Register as a unit. A budget miss must not mark any file as bundled.
// Each caller registers its own set because their execution order may vary.
function register(files, root, embedded) {
  const assets = [],
    fresh = new Map();
  let size = 0;
  for (const file of files) {
    const stat = fs.statSync(file);
    if (!stat.isFile() || stat.size > 768000) return;
    const name = virtualFile(root, file);
    if (!embedded.has(name)) {
      fresh.set(name, stat.size);
      size += stat.size;
    }
    if (embedded.size + fresh.size > 128 || embedded.bytes + size > 2 << 20) return;
    assets.push([name, fs.readFileSync(file, "utf8")]);
  }
  for (const [name, bytes] of fresh) embedded.set(name, bytes);
  embedded.bytes += size;
  return "globalThis.registerSources(" + JSON.stringify(assets) + ");\n";
}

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
    if (!file.startsWith(root + path.sep) || !fs.existsSync(file) || !fs.statSync(file).isFile())
      return;
    files.push(file);
  }
  return files;
}

// Published packages sometimes read a JS template as text, rather than
// import it. Only literal paths rooted at the requesting module are eligible.
exports.adjacentSources = (source, file, root, embedded) => {
  if (source.length > 512000 || !source.includes("__dirname") || !source.includes("readFile"))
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
      candidate = path.resolve(dir, ...node.arguments.slice(1).map((a) => a.value));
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
  const locals = new Map(),
    reads = [],
    files = new Set();
  walk(tree, (node) => {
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
  for (const arg of reads) {
    const name = arg?.type === "Identifier" ? locals.get(arg.name) : locate(arg);
    if (name) files.add(name);
  }
  if (!files.size) return source;
  const bridge = register(files, root, embedded);
  const start = tree.body.find((n) => !n.directive)?.start;
  if (bridge && start !== undefined) return source.slice(0, start) + bridge + source.slice(start);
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
    if (n.type === "CallExpression" && ["readFile", "readFileSync"].includes(member(n.callee)))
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
      tail.every((arg) => typeof arg.value === "string" && !path.isAbsolute(arg.value))
    )
      return path.resolve(start, ...tail.map((arg) => arg.value));
  }
  for (const arg of reads) {
    const target = locate(arg);
    if (
      target &&
      target.startsWith(root + path.sep) &&
      /\.(?:[cm]?js|json|css|html?|svg|txt|xml|yaml|yml|hbs|md)$/i.test(target) &&
      fs.existsSync(target)
    )
      files.add(target);
  }
}

// Some CLIs use require.resolve() to find their own text resources or
// package directory. Resolve literal paths against the staged tree only.
exports.resolvedPaths = async (source, file, root, embedded, build) => {
  if (source.length > 512000 || !/\brequire\s*\.\s*resolve\s*\(/.test(source)) return source;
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
    if (!/^(?:@?[\w.-]+\/)*[\w.-]+\/?$/.test(spec) || (!relative && spec.includes(".."))) continue;
    if (relative && !path.resolve(cwd, spec).startsWith(root + path.sep)) continue;
    const item = await build.resolve(spec, {
      kind: "require-call",
      importer: file,
      resolveDir: cwd,
      pluginData: { checking: true },
    });
    if (item.errors.length || item.external || !item.path.startsWith(root + path.sep)) continue;
    if (relative && /\.(?:[cm]?js|json)$/.test(item.path)) files.add(item.path);
    resolved.set(node, item.path);
    changes.push({ node, name: virtualFile(root, item.path) });
  }
  if (resolved.size && source.includes("readFile")) dependencyFiles(ast, resolved, root, files);
  if (!changes.length) return source;
  const bridge = files.size ? register(files, root, embedded) : "";
  if (bridge === undefined) return source;
  for (const { node, name } of changes.sort((a, b) => b.node.start - a.node.start))
    source = source.slice(0, node.start) + JSON.stringify(name) + source.slice(node.end);
  const start = ast.body.find((n) => !n.directive)?.start ?? 0;
  return source.slice(0, start) + bridge + source.slice(start);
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
    requests = [],
    files = new Set();
  const cwd = path.dirname(file);
  walk(ast, (n) => {
    if (n.type !== "CallExpression") return;
    const [a, b] = n.arguments;
    const op = member(n.callee);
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
      ["globSync", "sync", "glob"].includes(op) &&
      typeof a?.value === "string" &&
      a.value.endsWith("/*.js") &&
      folders.test(a.value.slice(0, -5)) &&
      b?.properties?.some((p) => p.key?.name === "cwd" && p.value?.name === "__dirname")
    )
      globs.add(a.value.slice(0, -5));
    if (n.callee.name === "require" && a && a.type !== "Literal") requests.push(n);
  });
  if (!requests.length) return source;
  const inside = (name) => name === root || name.startsWith(root + path.sep);
  for (const d of globs) {
    const dir = path.resolve(cwd, d);
    if (!inside(dir) || !fs.existsSync(dir) || !fs.statSync(dir).isDirectory()) continue;
    for (const leaf of fs.readdirSync(dir).sort()) {
      if (segment.test(leaf)) files.add(path.join(dir, leaf));
    }
  }
  // Some bin scripts search a list of package directories and append a fixed
  // module suffix to the selected directory.
  for (const n of requests) {
    const arg = n.arguments[0];
    const suffix = arg.right?.value;
    if (arg.operator !== "+" || typeof suffix !== "string" || !/^\/[\w-]+$/.test(suffix)) continue;
    for (const d of dirs) {
      const target = path.resolve(cwd, d + suffix + ".js");
      if (inside(target) && fs.existsSync(target)) files.add(target);
    }
  }
  if (!files.size || files.size > 64) return source;
  const assets = register(files, root, embedded),
    routes = [];
  if (!assets) return source;
  for (const f of files) {
    const name = virtualFile(root, f);
    const spec = "./" + path.relative(cwd, f).split(path.sep).join("/");
    routes.push(
      "case " +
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
      source.slice(0, item.callee.start) + "__loadBundledSource" + source.slice(item.callee.end);
  const start = ast.body.find((n) => !n.directive)?.start ?? 0;
  const bridge =
    assets +
    "function __loadBundledSource(name){switch(name){" +
    routes.join("") +
    "}return require(name)}\n";
  return source.slice(0, start) + bridge + source.slice(start);
};

// A CLI can choose an ESM formatter by building a filename under __dirname,
// then importing its file URL. A browser cannot import that virtual URL.
// Enumerate only literal sibling folders with one variable filename, and
// route the corresponding URL through ordinary static imports.
exports.fileImports = (source, file, root) => {
  if (
    source.length > 512000 ||
    !source.includes("__dirname") ||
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
    files = new Set(),
    calls = [];
  walk(program, (node) => {
    if (node.type === "ImportExpression" && member(node.source.callee) === "pathToFileURL")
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
    if (parts.some((part) => typeof part !== "string" || !folders.test(part))) return;
    const dir = path.resolve(cwd, ...parts);
    if (!dir.startsWith(root + path.sep) || !fs.existsSync(dir) || !fs.statSync(dir).isDirectory())
      return;
    for (const leaf of fs.readdirSync(dir).sort()) {
      if (/^[\w-]+\.[cm]?js$/.test(leaf) && leaf.endsWith(last.quasis[1].value.cooked))
        files.add(path.join(dir, leaf));
    }
  });
  if (!files.size || !calls.length || files.size > 48 || calls.length > 8) return source;
  const routes = [];
  for (const candidate of files) {
    const virtual = virtualFile(root, candidate);
    const spec = "./" + path.relative(cwd, candidate).split(path.sep).join("/");
    routes.push(
      "case " + JSON.stringify(virtual) + ":return import(" + JSON.stringify(spec) + ");",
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
