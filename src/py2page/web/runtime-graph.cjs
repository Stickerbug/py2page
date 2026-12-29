// A trusted test runner may implement a second CommonJS loader. Its source
// inputs are files, not just module exports. Follow only literal imports under
// the staged npm tree. Never evaluate code or follow a guest-supplied filename.
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const { isBuiltin } = require("node:module");
const { parse } = require("./parser.cjs");
const { walk } = require("./inspect.cjs");

// esbuild ties the top-level await capability to lowering of async functions.
// Temporarily represent only module-level awaits as calls. Restore their exact
// operator precedence after lowering. Neither pass uses textual await matching.
exports.withTopLevel = async (source, options, compiler) => {
  const prepared = await compiler.transform(source, {
    ...options,
    supported: {},
  });
  const code = prepared.code;
  let marker = "__moduleAwait";
  while (code.includes(marker)) marker += "_";
  const parseModule = (text) =>
    parse(text, {
      ecmaVersion: "latest",
      sourceType: "module",
      allowHashBang: true,
    });
  const edits = [];
  function apply(text) {
    for (const [start, end, replacement] of edits.sort((a, b) => b[0] - a[0]))
      text = text.slice(0, start) + replacement + text.slice(end);
    return text;
  }
  const stack = [parseModule(code)];
  while (stack.length) {
    const node = stack.pop();
    if (!node?.type || /Function(Expression|Declaration)$/.test(node.type))
      continue;
    if (node.type === "ForOfStatement" && node.await) return;
    if (node.type === "AwaitExpression") {
      edits.push(
        [node.start, node.start + 5, marker + "("],
        [node.end, node.end, ")"],
      );
      if (edits.length > 2048) return;
    }
    for (const v of Object.values(node)) {
      if (Array.isArray(v)) for (const child of v) stack.push(child);
      else if (v?.type) stack.push(v);
    }
  }
  if (!edits.length) return;
  const result = await compiler.transform(apply(code), {
    ...options,
    loader: "js",
  });
  const expected = edits.length;
  edits.length = 0;
  walk(parseModule(result.code), (node) => {
    if (node.type === "CallExpression" && node.callee.name === marker)
      edits.push(
        [node.start, node.callee.end, "(await "],
        [node.end, node.end, ")"],
      );
  });
  if (edits.length !== expected) return;
  result.code = apply(result.code);
  return result;
};

// Link only finite package-local fork targets. A dynamic filename or a
// workspace upload must never cause a script to be added to the graph.
exports.scripts = (root, entries) => {
  const modules = new Set();
  const children = new Set();
  // Do not scan siblings such as unused bin programs, tests or examples.
  const pending = new Set(entries);
  let budget = 24 << 20;
  function follow(dir, spec) {
    if (
      typeof spec !== "string" ||
      !/^\.{1,2}\//.test(spec) ||
      spec.length > 320 ||
      /[\\\0]/.test(spec) ||
      spec.split("/").includes("node_modules")
    )
      return;
    const base = path.resolve(dir, spec);
    if (!base.startsWith(root + path.sep)) return;
    for (const suffix of ["", ".js", ".cjs", ".mjs", "/index.js"]) {
      const target = base + suffix;
      if (!/\.[cm]?js$/.test(target)) continue;
      if (fs.existsSync(target) && fs.statSync(target).isFile()) {
        if (pending.size < 2048) pending.add(target);
        return;
      }
    }
  }
  function scan(file) {
    const size = fs.statSync(file).size;
    if (size > 2 << 20 || size > budget) return;
    budget -= size;
    const source = fs.readFileSync(file, "utf8");
    if (
      !/child_process|executeId|executeFile|require|import|export/.test(source)
    )
      return;
    let tree;
    try {
      tree = parse(source, {
        ecmaVersion: "latest",
        sourceType: "module",
        allowHashBang: true,
        allowReturnOutsideFunction: true,
      });
    } catch {
      return;
    }
    const bindings = new Map(),
      calls = [],
      loaders = [];
    const directory = path.dirname(file);
    const childModule = source.includes("child_process");
    const threadModule = source.includes("worker_threads");
    walk(tree, (node) => {
      if (
        node.source?.type === "Literal" &&
        /^(?:Import|Export)/.test(node.type)
      )
        follow(directory, node.source.value);
      if (node.type === "CallExpression" && node.callee.name === "require")
        follow(directory, node.arguments[0]?.value);
      if (node.type === "VariableDeclarator" && node.id.name)
        bindings.set(
          node.id.name,
          bindings.has(node.id.name) ? null : node.init,
        );
      if (
        threadModule &&
        node.type === "NewExpression" &&
        (node.callee.property?.name || node.callee.name) === "Worker" &&
        !node.arguments[1]?.properties?.some((p) => p.key?.name === "eval")
      )
        calls.push(node.arguments[0]);
      if (
        childModule &&
        node.type === "CallExpression" &&
        (node.callee.property?.name || node.callee.name) === "fork"
      )
        calls.push(node.arguments[0]);
      if (
        childModule &&
        node.type === "CallExpression" &&
        (node.callee.property?.name || node.callee.name) === "spawn"
      ) {
        const [command, argv] = node.arguments;
        if (
          command?.value === "node" ||
          (command?.object?.name === "process" &&
            command.property?.name === "execPath")
        )
          calls.push(argv?.elements?.[0] || argv);
      }
      if (
        node.type === "CallExpression" &&
        /^(?:executeId|executeFile)$/.test(node.callee.property?.name)
      )
        loaders.push(node.arguments[0]);
      // Plugin descriptors can hand a module URL to a separately linked
      // worker. Only follow a literal filename relative to this module.
      if (
        node.type === "Property" &&
        ["filename", "module"].includes(node.key.name || node.key.value) &&
        node.value.type === "NewExpression" &&
        node.value.callee.name === "URL" &&
        node.value.arguments[0]?.type === "Literal" &&
        node.value.arguments[1]?.object?.type === "MetaProperty" &&
        node.value.arguments[1].property?.name === "url"
      )
        loaders.push(node.value);
      if (node.type === "ImportExpression" && node.source.type === "Identifier")
        loaders.push(node.source);
    });
    function argument(node, depth = 0) {
      if (depth > 6 || !node) return;
      if (node.type === "Identifier")
        return argument(bindings.get(node.name), depth + 1);
      if (node.type === "Literal" && typeof node.value === "string")
        return node.value;
      if (node.type === "ArrayExpression")
        return argument(node.elements[0], depth + 1);
      if (
        node.type === "MemberExpression" &&
        ["href", "pathname"].includes(node.property.name)
      )
        return argument(node.object, depth + 1);
      if (node.type !== "CallExpression" && node.type !== "NewExpression")
        return;
      const callee = node.callee.property?.name || node.callee.name;
      if (/^(?:resolve|join|URL|fileURLToPath|pathToFileURL)$/.test(callee))
        return argument(
          node.arguments[callee === "URL" ? 0 : node.arguments.length - 1],
          depth + 1,
        );
    }
    for (const call of [...calls, ...loaders]) {
      const spec = argument(call);
      if (!spec || !/^(?:\.{1,2}\/)?(?:[\w-]+\/)*[\w.-]+\.[cm]?js$/.test(spec))
        continue;
      const target = path.resolve(path.dirname(file), spec);
      if (
        target === file ||
        !target.startsWith(root + path.sep) ||
        !fs.existsSync(target) ||
        !fs.statSync(target).isFile()
      )
        continue;
      const isChild = calls.includes(call);
      if (!isChild && modules.size > 16) continue;
      (isChild ? children : modules).add(target);
      // The worker entry can in turn load relative imports or literal plugins.
      if (pending.size < 2048) pending.add(target);
      if (children.size > 16) throw Error("Too many static child commands");
    }
  }
  for (const file of pending) {
    if (budget <= 0) break;
    scan(file);
  }
  if (children.size && modules.size > 16)
    throw Error("Too many module launchers");
  return { children: [...children].sort(), modules: [...modules].sort() };
};

exports.record = (tree, resolved, roots) => {
  const bindings = new Map();
  const requests = [];
  walk(tree, (node) => {
    if (node.type === "VariableDeclarator" && node.id.name) {
      const key = node.id.name;
      bindings.set(key, bindings.has(key) ? null : node.init);
    }
    if (
      node.type === "CallExpression" &&
      /^(?:load|require)(?:[A-Z]\w*)?Module$/.test(node.callee.property?.name)
    )
      requests.push(...node.arguments);
  });
  for (const arg of requests) {
    const file = resolved.get(
      arg.type === "Identifier" ? bindings.get(arg.name) : arg,
    );
    if (file && /\.c?js$/.test(file)) roots.add(file);
  }
};

function imports(source, core) {
  const specs = new Set();
  if (!source.includes("require")) return specs;
  let tree;
  try {
    tree = parse(source, {
      ecmaVersion: "latest",
      sourceType: "script",
      allowHashBang: true,
      allowReturnOutsideFunction: true,
    });
  } catch {
    return specs;
  }
  walk(tree, (node) => {
    if (
      node.type !== "CallExpression" ||
      node.callee.name !== "require" ||
      node.arguments.length !== 1
    )
      return;
    const spec = node.arguments[0].value;
    if (typeof spec === "string" && isBuiltin(spec))
      core.add(spec.replace(/^node:/, ""));
    else if (
      typeof spec === "string" &&
      spec.length <= 256 &&
      /^(?:@?[\w.-]+\/)*[\w.-]+\/?$/.test(spec)
    )
      specs.add(spec);
  });
  return specs;
}

exports.graph = async (build, root, entries, files, core) => {
  const queue = new Set(entries);
  let total = files.bytes || 0;
  const inside = (file) => file.startsWith(root + path.sep);
  function keep(file) {
    if (files.has(file)) return;
    const stat = fs.statSync(file);
    total += stat.size;
    if (
      !inside(file) ||
      !stat.isFile() ||
      stat.size > 2 << 20 ||
      total > 12 << 20 ||
      files.size >= 1200
    )
      throw Error("Dynamic CommonJS sources exceed the file or size budget");
    files.add(file);
  }
  const resolved = new Map();
  for (const file of queue) {
    if (files.has(file) || !inside(file) || !/\.(?:c?js|json)$/.test(file))
      continue;
    keep(file);
    const dir = path.dirname(file);
    for (let d = dir; inside(d); d = path.dirname(d)) {
      const manifest = path.join(d, "package.json");
      if (fs.existsSync(manifest)) keep(manifest);
    }
    if (file.endsWith(".json")) continue;
    for (const spec of imports(fs.readFileSync(file, "utf8"), core)) {
      if (spec.startsWith(".") && !inside(path.resolve(dir, spec))) continue;
      const key = dir + "\0" + spec;
      if (resolved.has(key)) continue;
      if (resolved.size >= 5000)
        throw Error("Too many dynamic CommonJS imports");
      const item = await build.resolve(spec, {
        kind: "require-call",
        importer: file,
        resolveDir: dir,
        pluginData: { checking: true },
      });
      resolved.set(key, true);
      if (!item.errors.length && !item.external && inside(item.path))
        queue.add(item.path);
    }
  }
  files.bytes = total;
};

// When a guest provides a module loader it may resolve package names kept in
// defaults, sets or a template. Only consider that file's declared imports.
// Resolution still happens under the staged tree, never in the browser.
const packages = new Map();
function dependencies(file, root) {
  for (
    let dir = path.dirname(file);
    dir.startsWith(root + path.sep);
    dir = path.dirname(dir)
  ) {
    const manifest = path.join(dir, "package.json");
    if (packages.has(manifest)) return packages.get(manifest);
    if (!fs.existsSync(manifest)) continue;
    const meta = JSON.parse(fs.readFileSync(manifest, "utf8"));
    const names = Object.keys(meta.dependencies || {}).filter((n) =>
      /^(?:@[\w.-]+\/)?[\w-][\w.-]*$/.test(n),
    );
    packages.set(manifest, names);
    return names;
  }
  return [];
}

exports.references = (source, file, root) => {
  if (
    source.length > 512000 ||
    !/require\s*\.\s*resolve|new Set\(|:\s*['"]@?[\w-]+/.test(source)
  )
    return [];
  const names = dependencies(file, root);
  if (!names.length) return [];
  let ast;
  try {
    ast = parse(source, {
      ecmaVersion: "latest",
      sourceType: "module",
      allowReturnOutsideFunction: true,
      allowHashBang: true,
    });
  } catch {
    return [];
  }
  const found = new Set();
  function record(node) {
    const spec = node?.value;
    if (
      typeof spec === "string" &&
      spec.length < 240 &&
      /^(?:@[\w.-]+\/)?[\w-][\w.-]*(?:\/[\w-][\w.-]*)*$/.test(spec) &&
      names.some((n) => spec === n || spec.startsWith(n + "/"))
    )
      found.add(spec);
  }
  walk(ast, (node) => {
    if (node.type === "Property") record(node.value);
    if (
      node.type === "NewExpression" &&
      node.callee.name === "Set" &&
      node.arguments[0]?.type === "ArrayExpression"
    )
      for (const item of node.arguments[0].elements) record(item);
    if (
      node.type !== "CallExpression" ||
      node.callee.object?.name !== "require" ||
      node.callee.property?.name !== "resolve"
    )
      return;
    const arg = node.arguments[0];
    if (arg?.type === "TemplateLiteral" && arg.expressions.length === 1) {
      const [prefix, suffix] = arg.quasis.map((q) => q.value.cooked);
      if (prefix?.length >= 4 && suffix !== null)
        for (const name of names)
          if (name.startsWith(prefix) && name.endsWith(suffix)) found.add(name);
    } else record(arg);
  });
  return found.size <= 40 ? [...found] : [];
};
