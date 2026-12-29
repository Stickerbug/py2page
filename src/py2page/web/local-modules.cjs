// Finite npm launchers, local module paths and installed plugin families.
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const { parse } = require("./parser.cjs");
const { walk } = require("./inspect.cjs");

const member = (n) =>
  n?.property?.name || n?.name || n?.expressions?.at(-1)?.property?.name;

function virtualFile(root, file) {
  return "/app/" + path.relative(root, file).split(path.sep).join("/");
}

// Identify the containing package from the staged path, including scoped and
// nested installs. No directory lookups outside that one package are allowed.
function withinPackage(root, file) {
  const parts = path.relative(root, file).split(path.sep);
  const nested = parts.lastIndexOf("node_modules") + 1;
  const owner = nested
    ? path.join(
        root,
        ...parts.slice(0, nested + (parts[nested].startsWith("@") ? 2 : 1)),
      )
    : root;
  return (f) =>
    f.startsWith(owner + path.sep) &&
    !path.relative(owner, f).split(path.sep).includes("node_modules");
}

// Resolve require(prefix + name), its template-literal equivalent and the
// delayed require() emitted by TypeScript. Preserve the runtime key and only
// add exact matches, with or without the implicit .js extension.
function localChoices(ast, file, root, changes) {
  const local = withinPackage(root, file);
  const base = path.dirname(file);
  const absolute = new Map();
  const visited = new Set();
  function relative(node) {
    if (
      node?.type !== "CallExpression" ||
      !["join", "resolve"].includes(member(node.callee)) ||
      node.arguments[0]?.name !== "__dirname" ||
      node.arguments.length < 2
    )
      return;
    const names = node.arguments.slice(1).map((x) => x.value);
    if (
      !names.every(
        (n) =>
          typeof n === "string" &&
          /^(?:(?:\.{1,2}|[\w.-]+)\/)*[\w.-]+$/.test(n),
      )
    )
      return;
    const target = path.resolve(base, ...names);
    if (
      !local(target) ||
      !/\.[cm]?js$/.test(target) ||
      !fs.statSync(target, { throwIfNoEntry: false })?.isFile()
    )
      return;
    return target;
  }
  for (const node of ast.body) {
    if (node.kind !== "const") continue;
    for (const { id, init } of node.declarations) {
      const target = relative(init);
      if (id.name && target) absolute.set(id.name, target);
    }
  }
  function candidates(node) {
    const file = absolute.get(node?.name) || relative(node);
    if (file) return [[virtualFile(root, file), file]];
    let prefix, suffix;
    if (node?.type === "TemplateLiteral" && node.expressions.length === 1) {
      prefix = node.quasis[0].value.cooked;
      suffix = node.quasis[1].value.cooked;
    } else if (node?.operator === "+" && node.right.type === "Identifier") {
      prefix = node.left.value;
      suffix = "";
    }
    if (
      typeof prefix !== "string" ||
      !/^\.{1,2}\/(?:[\w.-]+\/)+$/.test(prefix) ||
      typeof suffix !== "string" ||
      !/^(?:\.[\w.-]+)?$/.test(suffix)
    )
      return;
    const dir = path.resolve(base, prefix);
    if (
      !local(dir) ||
      !fs.statSync(dir, { throwIfNoEntry: false })?.isDirectory()
    )
      return;
    const options = [];
    for (const leaf of fs.readdirSync(dir, { withFileTypes: true })) {
      if (!leaf.isFile() || !/^[\w-][\w.-]*\.[cm]?js$/.test(leaf.name))
        continue;
      const dest = path.join(dir, leaf.name);
      if (leaf.name.endsWith(suffix)) options.push([prefix + leaf.name, dest]);
      const stem = leaf.name.slice(0, -3);
      if (leaf.name.endsWith(".js") && stem.endsWith(suffix))
        options.push([prefix + stem, dest]);
      if (options.length > 192) return;
    }
    return options;
  }
  function add(call, key) {
    if (visited.has(call.start) || visited.size >= 12) return;
    const options = candidates(key);
    if (!options?.length) return;
    const routes = options.sort().map(([name, target]) => {
      const spec = "./" + path.relative(base, target).split(path.sep).join("/");
      return (
        "case " +
        JSON.stringify(name) +
        ":return require(" +
        JSON.stringify(spec) +
        ");"
      );
    });
    changes.push({
      start: call.callee.start,
      end: call.callee.end,
      code: "(key=>{switch(key){" + routes.join("") + "}return require(key)})",
    });
    visited.add(call.start);
  }
  walk(ast, (n) => {
    if (
      n.type === "CallExpression" &&
      n.callee.name === "require" &&
      n.arguments.length === 1
    )
      add(n, n.arguments[0]);
    if (n.type !== "SequenceExpression" || n.expressions.length !== 2) return;
    const [set, then] = n.expressions;
    if (
      set.type !== "AssignmentExpression" ||
      set.operator !== "=" ||
      !set.left.name ||
      member(then.callee) !== "then" ||
      then.arguments.length !== 1
    )
      return;
    const call = then.arguments[0].body;
    if (
      call?.callee?.name === "require" &&
      call.arguments.length === 1 &&
      call.arguments[0].name === set.left.name
    )
      add(call, set.right);
  });
}

exports.withinPackage = withinPackage;
exports.localChoices = localChoices;

// A small bin may pass a literal entry name to a sibling ESM runner. Only
// remember arguments to a statically imported function. The runner must
// still convert a filename to a URL before its dynamic import can use it.
exports.entryArguments = (source, file, root, targets) => {
  if (!source.includes("import")) return;
  let program;
  try {
    program = parse(source, {
      ecmaVersion: "latest",
      sourceType: "module",
      allowHashBang: true,
    });
  } catch {
    return;
  }
  const imported = new Map();
  const local = withinPackage(root, file);
  for (const node of program.body) {
    if (
      node.type !== "ImportDeclaration" ||
      !/^\.{1,2}\/[\w./-]+\.[cm]?js$/.test(node.source.value)
    )
      continue;
    const helper = path.resolve(path.dirname(file), node.source.value);
    if (!local(helper)) continue;
    for (const binding of node.specifiers)
      imported.set(binding.local.name, helper);
  }
  for (const statement of program.body) {
    const expr = statement.expression;
    const call = expr?.type === "AwaitExpression" ? expr.argument : expr;
    if (call?.type !== "CallExpression" || call.arguments.length !== 1)
      continue;
    const helper = imported.get(call.callee.name);
    const name = call.arguments[0].value;
    if (
      !helper ||
      typeof name !== "string" ||
      !/^(?:[\w-]+\/)+[\w.-]+\.[cm]?js$/.test(name)
    )
      continue;
    const entry = path.resolve(root, name);
    if (
      !local(entry) ||
      !fs.statSync(entry, { throwIfNoEntry: false })?.isFile()
    )
      continue;
    if (!targets.has(helper)) targets.set(helper, new Set());
    if (targets.get(helper).size < 16) targets.get(helper).add(entry);
  }
};

// A compiler or linter can load an explicitly installed parser or plugin by
// a logical name, and a shared config may in turn extend its base config.
// Register one extra level only when the same package is actually hoisted.
// Never resolve against files from the builder's environment.
exports.pluginNames = (meta, root) => {
  const deps = new Set(Object.keys(meta.dependencies));
  const out = new Set();
  const configs = [];
  for (const name of deps) {
    const match =
      /^((?:@[\w.-]+\/)?[\w.-]+)-(config|plugin|formatter|preset)-[\w.-]+$/.exec(
        name,
      );
    if (match && deps.has(match[1])) {
      out.add(name);
      if (match[2] === "config") configs.push([name, match[1]]);
    }
    const scoped = /^(@[\w.-]+)\/([\w.-]+)-plugin$/.exec(name);
    if (scoped && deps.has(scoped[2])) {
      out.add(name);
      const parser = scoped[1] + "/parser";
      if (deps.has(parser)) out.add(parser);
    }
  }
  for (const [name, host] of configs.slice(0, 16)) {
    const dir = path.join(root, "node_modules", name);
    const manifest = path.join(dir, "package.json");
    if (!fs.existsSync(manifest)) continue;
    const child = JSON.parse(fs.readFileSync(manifest, "utf8"));
    for (const other of Object.keys(child.dependencies || {})) {
      if (
        other.length > 214 ||
        !/^(?:@[\w.-]+\/)?[a-zA-Z0-9][\w.-]*$/.test(other) ||
        !other.startsWith(host + "-config-") ||
        fs.existsSync(path.join(dir, "node_modules", other)) ||
        !fs.existsSync(path.join(root, "node_modules", other, "package.json"))
      )
        continue;
      out.add(other);
    }
  }
  return [...out].sort().slice(0, 32);
};
