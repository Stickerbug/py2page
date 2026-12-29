// Source inspection only. Parse literal declarations and statically known
// callable class bodies. Never execute an input expression on the builder.
"use strict";
const { parse } = require("./parser.cjs");

function walk(root, visit) {
  const stack = [root];
  while (stack.length) {
    const node = stack.pop();
    if (!node?.type) continue;
    visit(node);
    for (const value of Object.values(node)) {
      if (Array.isArray(value)) {
        for (const item of value) if (item?.type) stack.push(item);
      } else if (value?.type) stack.push(value);
    }
  }
}

exports.walk = walk;

// A split bundle can import a short require-wrapper from an adjacent chunk.
// Only collect literal specifiers when a real Node createRequire factory is
// present. This is an overestimate of possible imports, never a source edit.
exports.forwardedModules = (source) => {
  if (
    source.length > 4 << 20 ||
    !source.includes("createRequire") ||
    !source.includes("import.meta")
  )
    return [];
  let ast;
  try {
    ast = parse(source, { ecmaVersion: "latest", sourceType: "module", allowHashBang: true });
  } catch {
    return [];
  }
  const factories = new Set(),
    functions = new Set(),
    modules = new Set();
  for (const stmt of ast.body) {
    if (stmt.type !== "ImportDeclaration") continue;
    for (const item of stmt.specifiers) {
      if (
        ["node:module", "module"].includes(stmt.source.value) &&
        item.imported?.name === "createRequire"
      )
        factories.add(item.local.name);
      else if (stmt.source.value.startsWith(".")) functions.add(item.local.name);
    }
  }
  if (!factories.size) return [];
  walk(ast, (n) => {
    if (
      n.type === "VariableDeclarator" &&
      n.init?.type === "CallExpression" &&
      factories.has(n.init.callee.name) &&
      n.id.name
    )
      functions.add(n.id.name);
  });
  walk(ast, (n) => {
    if (n.type !== "CallExpression" || n.arguments.length !== 1 || !functions.has(n.callee.name))
      return;
    const spec = n.arguments[0].value;
    if (typeof spec === "string" && /^(?:node:)?[a-z_]+(?:\/[a-z_]+)?$/.test(spec))
      modules.add(spec.replace(/^node:/, ""));
  });
  return [...modules].sort();
};

// Node 22.12+ lets ES modules export a specific value to CommonJS callers.
// esbuild's require() normally returns a namespace, even with this named export.
exports.hasCommonExport = (source) => {
  if (!/['"]module\.exports['"]/.test(source)) return false;
  try {
    const ast = parse(source, { ecmaVersion: "latest", sourceType: "module", allowHashBang: true });
    return ast.body.some(
      (n) =>
        n.type === "ExportNamedDeclaration" &&
        n.specifiers.some((spec) => spec.exported.value === "module.exports"),
    );
  } catch {
    return false;
  }
};
const literal = (node) => (node?.type === "Literal" ? node.value : undefined);

// A few older CJS libraries hide a fixed require behind eval(). Restore only
// the literal import and optional property reads so esbuild can link it.
function fixedImport(node) {
  if (node.type !== "CallExpression" || node.callee.name !== "eval" || node.arguments.length !== 1)
    return;
  const arg = node.arguments[0];
  const text =
    arg.type === "TemplateLiteral" && !arg.expressions.length
      ? arg.quasis[0].value.cooked
      : literal(arg);
  if (
    typeof text !== "string" ||
    text.length > 320 ||
    !/^\s*require\(\s*(['"])[-./@:\w]+\1\s*\)(?:\.[A-Za-z_$][\w$]*)*\s*$/.test(text)
  )
    return;
  return { start: node.start, end: node.end, code: "(" + text + ")" };
}

function properties(node) {
  const data = Object.create(null);
  if (node?.type === "ObjectExpression") {
    for (const field of node.properties) {
      if (!field.computed && field.key?.name) data[field.key.name] = literal(field.value);
    }
  }
  return data;
}

function entries(object) {
  if (object?.type !== "ObjectExpression") return [];
  return object.properties
    .filter((p) => p.type === "Property" && !p.computed)
    .map((p) => [p.key.name || literal(p.key), p.value]);
}

function parseArgsOptions(node, options) {
  if (
    node.type !== "CallExpression" ||
    (node.callee.name || node.callee.property?.name) !== "parseArgs"
  )
    return;
  const config = entries(node.arguments[0]).find(([key]) => key === "options");
  for (const [name, record] of entries(config?.[1])) {
    if (options.length >= 512) break;
    const { type, short } = properties(record);
    if (
      !["boolean", "string"].includes(type) ||
      typeof name !== "string" ||
      !/^[\w][\w-]{0,80}$/.test(name)
    )
      continue;
    const alias = typeof short === "string" && /^\w$/.test(short) ? "-" + short + ", " : "";
    options.push([alias + "--" + name + (type === "string" ? " <value>" : ""), ""]);
  }
}

// Node resolves CommonJS requires at the point of use. Keep an unavailable
// branch lazy, while rejecting missing unconditional dependencies at build time.
exports.conditionalRequire = (source, name) => {
  if (source.length > 1 << 20) return false;
  let ast;
  try {
    ast = parse(source, {
      ecmaVersion: "latest",
      sourceType: "module",
      allowHashBang: true,
      allowReturnOutsideFunction: true,
    });
  } catch {
    return false;
  }
  const stack = [[ast, false]];
  let found = false;
  while (stack.length) {
    const [node, conditional] = stack.pop();
    if (
      node.type === "CallExpression" &&
      node.callee.name === "require" &&
      literal(node.arguments[0]) === name
    ) {
      if (!conditional) return false;
      found = true;
    }
    for (const [key, child] of Object.entries(node)) {
      const lazy =
        conditional ||
        (node.type === "TryStatement" && key === "block" && !!node.handler) ||
        (["IfStatement", "ConditionalExpression"].includes(node.type) && key !== "test") ||
        (["FunctionDeclaration", "FunctionExpression", "ArrowFunctionExpression"].includes(
          node.type,
        ) &&
          key === "body") ||
        (node.type === "LogicalExpression" && key === "right") ||
        (node.type === "SwitchCase" && key === "consequent");
      if (Array.isArray(child)) {
        for (const value of child) if (value?.type) stack.push([value, lazy]);
      } else if (child?.type) stack.push([child, lazy]);
    }
  }
  return found;
};

function declaration(node) {
  if (node.type !== "CallExpression" || node.callee?.type !== "MemberExpression") return;
  const method = node.callee.property.name;
  const args = node.arguments;
  const first = literal(args[0]);
  if (typeof first !== "string" || first.length > 160) return;
  let signature, help;
  if (method === "option" || method === "requiredOption") {
    if (first.startsWith("-")) {
      signature = first;
      help = literal(args[1]);
    } else if (/^[\w][\w-]*$/.test(first)) {
      const opt = properties(args[1]);
      const kinds = ["string", "boolean", "number", "count"];
      const type = opt.type || kinds.find((key) => opt[key] === true);
      if (!kinds.includes(type)) return;
      const alias =
        typeof opt.alias === "string" && /^\w$/.test(opt.alias) ? "-" + opt.alias + ", " : "";
      signature = alias + "--" + first;
      if (!["boolean", "count"].includes(type)) signature += " <" + type + ">";
      help = opt.describe || opt.description;
    }
  } else if (method === "add_argument" && first.startsWith("-")) {
    const opts = properties(args.at(-1));
    if (["version", "help"].includes(opts.action)) return;
    const flags = args.map(literal).filter((a) => typeof a === "string" && a.startsWith("-"));
    signature = flags.join(", ");
    if (!["store_true", "store_false", "count", "store_const"].includes(opts.action))
      signature += " <" + (opts.metavar || opts.type || "value") + ">";
    help = opts.help;
  }
  if (signature && !/[\r\n]/.test(signature))
    return [signature, typeof help === "string" ? help.slice(0, 360) : ""];
}

// Some libraries make callable instances with a Function subclass whose
// constructor always passes constant strings to super(). Compile such literals
// into normal code in the worker module. Dynamic source evaluation remains off.
function callable(node) {
  const parent = node.superClass;
  if (!parent) return;
  const target = (parent.type === "CallExpression" ? parent.arguments : [parent]).find(
    (n) => n.type === "Identifier" && n.name === "Function",
  );
  if (!target) return;
  const ctor = node.body.body.find((n) => n.kind === "constructor");
  const call = ctor?.value.body.body.find(
    (n) => n.expression?.callee?.type === "Super",
  )?.expression;
  if (!call) return;
  const compiled = constantFunction(call);
  if (!compiled) return;
  const code =
    "(class extends Function {constructor(...a) {" +
    "if(JSON.stringify(a)===" +
    JSON.stringify(JSON.stringify(compiled.parts)) +
    ")" +
    "return Object.setPrototypeOf(" +
    compiled.source +
    ",new.target.prototype);super(...a)}})";
  return { start: target.start, end: target.end, code };
}

function constantFunction(call) {
  const parts = call.arguments.map(literal);
  if (!parts.every((p) => typeof p === "string") || parts.join("").length > 8192) return;
  const params = parts.slice(0, -1).join(",");
  const body = parts.at(-1) || "";
  // A legacy way to get the global object. In a worker the correct receiver
  // is globalThis, independent of strict mode and of the call site's scope.
  if (parts.length === 1 && /^\s*return\s+this\s*;?\s*$/.test(body))
    return { parts, source: "(function anonymous(){return globalThis})" };
  let source = "(function anonymous(" + params + "){\n" + body + "\n})";
  const ast = parse(source, { ecmaVersion: "latest" });
  if (ast.body.length !== 1 || ast.body[0].expression?.type !== "FunctionExpression") return;
  // ESM is strict. Replace references to the function itself with its own name.
  const edits = [];
  if (fnUsesThis(ast.body[0].expression)) throw Error("Depends on sloppy-mode this");
  walk(ast, (n) => {
    if (
      n.type === "MemberExpression" &&
      n.object?.name === "arguments" &&
      !n.computed &&
      n.property?.name === "callee"
    )
      edits.push(n);
  });
  for (const { start, end } of edits.sort((a, b) => b.start - a.start))
    source = source.slice(0, start) + "anonymous" + source.slice(end);
  parse(source, { ecmaVersion: "latest", sourceType: "module" });
  return { parts, source, fn: ast.body[0].expression };
}

function fnUsesThis(fn) {
  // Methods and classes have their own this. Only convert constructors whose
  // top-level body makes no assumptions about the sloppy-mode global object.
  const pending = [fn.body];
  while (pending.length) {
    const n = pending.pop();
    if (!n?.type || /^(?:Function|Class)(?:Declaration|Expression)$/.test(n.type)) continue;
    if (n.type === "ThisExpression") return true;
    for (const value of Object.values(n)) {
      if (Array.isArray(value)) pending.push(...value);
      else if (value?.type) pending.push(value);
    }
  }
  return false;
}

function functionConstructor(node) {
  if (node.type !== "NewExpression" && node.type !== "CallExpression") return false;
  const c = node.callee;
  return (
    c.name === "Function" ||
    (c.type === "MemberExpression" &&
      !c.computed &&
      c.property.name === "Function" &&
      ["self", "global", "globalThis", "window"].includes(c.object.name))
  );
}

// A common CJS-to-ESM bridge constructs an import function from a fixed string.
// Expose only statically observed local specifiers to the linker. No interpolation
// of a command-line value, and no evaluation of text on the build host.
function importBridge(node, calls) {
  const call = node.init;
  if (
    node.type !== "VariableDeclarator" ||
    node.id.type !== "Identifier" ||
    call?.type !== "NewExpression" ||
    call.callee.name !== "Function"
  )
    return;
  const { fn } = constantFunction(call) || {};
  if (!fn || fn.params.length !== 1 || fn.body.body.length !== 1) return;
  const expr = fn.body.body[0].argument;
  if (
    expr?.type !== "ImportExpression" ||
    expr.source.type !== "Identifier" ||
    expr.source.name !== fn.params[0].name
  )
    return;
  const paths = [...(calls.get(node.id.name) || [])];
  if (!paths.length || paths.length > 32) return;
  let code = "(specifier=>{switch(specifier){";
  for (const path of paths) {
    const key = JSON.stringify(path);
    code += "case " + key + ":return import(" + key + ");";
  }
  code += 'default:return Promise.reject(new Error("Unbundled module: "+specifier))}})';
  return { start: call.start, end: call.end, code };
}

// Node lets async entry points finish through the event loop. An unawaited
// top-level import or main() can still own pending browser work (e.g. Wasm
// instantiation) when all emulated timers have drained.
exports.trackEntries = (source) => {
  if (source.length > 2 << 20 || !/\b(?:async|Promise|import\s*\()/.test(source)) return source;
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
  const calls = [];
  for (const statement of ast.body) {
    if (statement.type !== "ExpressionStatement") continue;
    let expr = statement.expression;
    if (expr.type === "UnaryExpression" && expr.operator === "void") expr = expr.argument;
    if (
      expr.type === "ImportExpression" ||
      (expr.type === "CallExpression" &&
        (expr.callee.type === "Identifier" ||
          ["then", "catch", "finally", "parseAsync"].includes(expr.callee.property?.name)))
    )
      calls.push(expr);
  }
  if (!calls.length || calls.length > 128) return source;
  for (const expr of calls.reverse())
    source =
      source.slice(0, expr.start) +
      "globalThis.__trackEntry(" +
      source.slice(expr.start, expr.end) +
      ")" +
      source.slice(expr.end);
  return source;
};

// TypeScript's UMD wrapper passes its module's require to the factory.
// Unshadow it only in that case, so esbuild can link the literal imports.
function commonLoader(node) {
  if (
    node.type !== "CallExpression" ||
    node.callee.type !== "FunctionExpression" ||
    node.callee.params.length !== 1 ||
    node.callee.params[0].type !== "Identifier" ||
    node.arguments.length !== 1 ||
    node.arguments[0].type !== "FunctionExpression" ||
    node.arguments[0].params[0]?.name !== "require" ||
    node.arguments[0].params[1]?.name !== "exports"
  )
    return;
  const factory = node.callee.params[0].name;
  let common = false,
    custom = false;
  walk(node.callee.body, (n) => {
    if (n.type !== "CallExpression" || n.callee.name !== factory) return;
    if (n.arguments[0]?.name === "require" && n.arguments[1]?.name === "exports") common = true;
    else custom = true;
  });
  if (common && !custom) {
    const { start, end } = node.arguments[0].params[0];
    return { start, end, code: "__unusedUmdRequire" };
  }
}

// Commander positional descriptions are distinct from options. Only a
// single unambiguous list feeds output slot inference.
function positional(node, slots) {
  if (
    node.type !== "CallExpression" ||
    node.callee.property?.name !== "argument" ||
    slots.length >= 64
  )
    return;
  const value = literal(node.arguments[0]);
  const name = typeof value === "string" && /^[<[]([\w.-]+)[>\]]$/.exec(value);
  if (!name) return;
  const help = literal(node.arguments[1]);
  slots.push({
    name: name[1],
    index: node.callee.property.start,
    help: typeof help === "string" ? help.slice(0, 200) : "",
  });
}

// Some legacy CommonJS launchers initialize an undeclared function-local
// variable. An ESM bundle is strict. Only add a declaration if every static
// reference is inside the same top-level function, after a plain assignment.
// Never shadow a declared name, a global, a strict function or a nested binding.
function localInitializers(ast, changes) {
  if (ast.body.some((n) => n.directive === "use strict" || /^(?:Import|Export)/.test(n.type)))
    return;
  const refs = new Map(),
    declared = new Set();
  walk(ast, (n) => {
    if (
      n.type === "VariableDeclarator" ||
      n.type === "ClassDeclaration" ||
      n.type === "FunctionDeclaration"
    )
      declared.add(n.id?.name);
    if (n.type === "CatchClause") declared.add(n.param?.name);
    if (n.params) for (const param of n.params) declared.add(param.name);
    if (n.type !== "Identifier") return;
    let record = refs.get(n.name);
    if (!record) refs.set(n.name, (record = { first: n.start, last: n.end, count: 0 }));
    record.first = Math.min(record.first, n.start);
    record.last = Math.max(record.last, n.end);
    record.count++;
  });
  for (const fn of ast.body) {
    if (fn.type !== "FunctionDeclaration" || fn.body.body.some((n) => n.directive === "use strict"))
      continue;
    for (const item of fn.body.body) {
      const expr = item.expression;
      if (
        expr?.type !== "AssignmentExpression" ||
        expr.operator !== "=" ||
        expr.left.type !== "Identifier" ||
        item.start !== expr.left.start ||
        !["Literal", "ObjectExpression", "ArrayExpression"].includes(expr.right.type)
      )
        continue;
      const name = expr.left.name,
        info = refs.get(name);
      if (
        !info ||
        info.count < 2 ||
        info.first !== expr.left.start ||
        info.last > fn.body.end ||
        name in globalThis ||
        /^(?:__.*|module|require|exports|self|window|document|arguments|event)$/.test(name)
      )
        continue;
      if (!declared.has(name)) changes.push({ start: item.start, end: item.start, code: "var " });
    }
  }
}

// Some legacy CommonJS loaders accept require as an argument, temporarily
// replace it to declare literal imports, then restore it. Preserve lazy loading
// with a finite resolver. Never emit an import based on a runtime string.
function lazyImports(body, changes) {
  const assign = (stmt, name) => {
    const expr = stmt?.expression;
    return (
      expr?.type === "AssignmentExpression" &&
      expr.operator === "=" &&
      expr.left.name === "require" &&
      expr.right.name === name
    );
  };
  for (let i = 0; i < body.length - 3; i++) {
    const factory = body[i].declarations?.[0];
    const saved = body[i + 1].declarations?.[0];
    const call = factory?.init;
    const proxy = factory?.id?.name;
    if (
      !proxy ||
      !saved?.id.name ||
      !assign(body[i + 2], proxy) ||
      body[i].declarations.length !== 1 ||
      body[i + 1].declarations.length !== 1 ||
      saved.init?.name !== "require" ||
      call?.type !== "CallExpression" ||
      call.callee.callee?.name !== "require" ||
      call.arguments.length !== 1 ||
      call.arguments[0]?.name !== "require"
    )
      continue;
    const pending = [],
      modules = new Set();
    for (const stmt of body.slice(i + 3, i + 132)) {
      if (assign(stmt, saved.id.name)) {
        if (!modules.size) break;
        const cases = [...modules].map((x) => "case " + x + ":return require(" + x + ");");
        const arg = call.arguments[0];
        changes.push(
          ...pending,
          {
            start: arg.start,
            end: arg.end,
            code:
              "(name)=>{switch(name){" +
              cases.join("") +
              "}throw Error('Undeclared import: '+name)}",
          },
          { start: body[i + 2].start, end: body[i + 2].end, code: ";" },
          { start: stmt.start, end: stmt.end, code: ";" },
        );
        return;
      }
      const expr = stmt.expression;
      if (
        expr?.type !== "CallExpression" ||
        expr.callee.name !== "require" ||
        !expr.arguments.length ||
        expr.arguments.length > 2 ||
        expr.arguments.some((arg) => typeof literal(arg) !== "string")
      )
        break;
      const key = literal(expr.arguments[0]);
      if (!/^[\w@.:/-]{1,256}$/.test(key)) break;
      modules.add(JSON.stringify(key));
      pending.push({ start: expr.callee.start, end: expr.callee.end, code: proxy });
    }
  }
}

// A tiny executable may hand an entry module to a version gate or
// asynchronous loader. Keep the gate. Only the stated module can run.
exports.forwardedCommand = (source) => {
  if (source.length > 8192 || !source.includes("require")) return;
  try {
    const ast = parse(source, { ecmaVersion: "latest", allowHashBang: true });
    const statements = ast.body.filter((s) => !s.directive && s.type !== "EmptyStatement");
    const call = statements[0]?.expression;
    if (
      statements.length !== 1 ||
      call?.type !== "CallExpression" ||
      call.callee.callee?.name !== "require" ||
      typeof literal(call.callee.arguments[0]) !== "string"
    )
      return;
    const file = literal(call.arguments[0]);
    if (typeof file === "string" && /^\.\.?\/[\w./-]+\.[mc]?js$/.test(file)) return file;
  } catch {
    // Leave other launchers to esbuild.
  }
};

// Track only constant bindings of process.argv in the selected launcher.
// Treat a read followed by a write to the same operand as an in-place edit.
function writtenArguments(ast) {
  const arrays = new Map(),
    indices = new Map(),
    written = new Set(),
    read = new Set();
  const origin = (expr, depth = 0) => {
    if (depth > 12) return;
    if (expr?.type === "Identifier") return arrays.get(expr.name);
    if (expr?.object?.name === "process" && expr.property?.name === "argv") return 0;
    if (
      expr?.type === "CallExpression" &&
      expr.callee.property?.name === "slice" &&
      expr.arguments.length === 1 &&
      Number.isInteger(literal(expr.arguments[0]))
    ) {
      const from = origin(expr.callee.object, depth + 1),
        start = literal(expr.arguments[0]);
      if (from !== undefined && start >= 0) return from + start;
    }
  };
  const slot = (expr) => {
    if (!expr) return;
    if (expr.type === "Identifier") return indices.get(expr.name);
    if (expr.type === "MemberExpression" && expr.computed) {
      const base = origin(expr.object),
        i = literal(expr.property);
      if (base !== undefined && Number.isInteger(i) && i >= 0) return base + i;
    }
  };
  for (const stmt of ast.body) {
    if (stmt.type !== "VariableDeclaration" || stmt.kind !== "const") continue;
    for (const { id, init } of stmt.declarations) {
      const base = origin(init);
      if (id.type === "Identifier") {
        if (base !== undefined) arrays.set(id.name, base);
        const n = slot(init);
        if (n !== undefined) indices.set(id.name, n);
      }
      if (base !== undefined && id.type === "ArrayPattern")
        id.elements.forEach((item, i) => {
          if (item?.type === "Identifier") indices.set(item.name, base + i);
        });
    }
  }
  walk(ast, (node) => {
    if (node.type !== "CallExpression") return;
    const name = node.callee.property?.name || node.callee.name;
    const i = slot(node.arguments[0]);
    if (!(i >= 2 && i <= 128)) return;
    if (/^(?:(?:writeFile|appendFile)(?:Sync)?|createWriteStream)$/.test(name)) written.add(i);
    if (/^(?:readFile(?:Sync)?|createReadStream)$/.test(name)) read.add(i);
  });
  return [...written].filter((i) => !read.has(i)).map((i) => i - 1);
}

// A CommonJS wrapper may hide literal imports from the static linker:
// function load(m, key) { return m.require(key); }  load(module, "path")
// Only inline a top-level, single-return wrapper with no shadowed reference.
function moduleWrappers(ast, changes) {
  const wrappers = new Map();
  for (const fn of ast.body) {
    if (
      fn.type !== "FunctionDeclaration" ||
      fn.async ||
      fn.generator ||
      fn.params.length !== 2 ||
      fn.params.some((p) => p.type !== "Identifier") ||
      fn.body.body.length !== 1
    )
      continue;
    const stmt = fn.body.body[0],
      c = stmt.argument;
    if (
      stmt.type === "ReturnStatement" &&
      c?.type === "CallExpression" &&
      c.callee.object?.name === fn.params[0].name &&
      !c.callee.computed &&
      c.callee.property?.name === "require" &&
      c.arguments.length === 1 &&
      c.arguments[0].name === fn.params[1].name
    )
      wrappers.set(fn.id.name, fn);
  }
  if (!wrappers.size) return;
  const calls = [];
  walk(ast, (n) => {
    function shadow(id) {
      if (!id) return;
      if (id.type === "Identifier") {
        if (id.name === "module" || id.name === "require") wrappers.clear();
        else if (wrappers.get(id.name) !== n) wrappers.delete(id.name);
      } else if (id.type === "AssignmentPattern") shadow(id.left);
      else if (id.type === "RestElement") shadow(id.argument);
      else if (id.type === "ArrayPattern") id.elements.forEach(shadow);
      else if (id.type === "ObjectPattern") id.properties.forEach((p) => shadow(p.value ?? p));
    }
    if (n.params) n.params.forEach(shadow);
    if (n.id) shadow(n.id);
    if (n.type === "CatchClause") shadow(n.param);
    if (n.type === "AssignmentExpression") shadow(n.left);
    if (n.type === "UpdateExpression") shadow(n.argument);
    if (n.type.startsWith("Import")) shadow(n.local);
    if (
      n.type === "CallExpression" &&
      wrappers.has(n.callee.name) &&
      n.arguments.length === 2 &&
      n.arguments[0].name === "module" &&
      typeof n.arguments[1].value === "string"
    )
      calls.push(n);
  });
  for (const c of calls) {
    if (wrappers.has(c.callee.name))
      changes.push({
        start: c.start,
        end: c.end,
        code: "require(" + JSON.stringify(c.arguments[1].value) + ")",
      });
  }
}

exports.inspectSource = (source, options, positions, trusted, writes) => {
  const lazy =
    source.length < 256000 &&
    /\brequire\s*=\s*[\w$]/.test(source) &&
    /\(\s*require\s*\)/.test(source);
  const legacy =
    options &&
    source.length <= 256000 &&
    /\brequire\s*\(/.test(source) &&
    /\n[ \t]*[a-zA-Z_$][\w$]*\s*=\s*(?:true|false|null|\{|\[|\d)/.test(source);
  const wrapped = /\.require\s*\(\s*\w+\s*\)/.test(source) && /\(\s*module\s*,/.test(source);
  const inspectWrites =
    writes &&
    /\bprocess\.argv\b/.test(source) &&
    /\b(?:writeFile|appendFile|createWriteStream)/.test(source);
  const dynamicFiles = trusted && /\bimport\s*\(\s*\w+\s*\)/.test(source);
  const umd =
    /\bdefine\.amd\b/.test(source) &&
    /\(\s*require\s*,\s*exports\s*\)/.test(source) &&
    !source.includes("__unusedUmdRequire");
  const wantsCalls = /\bextends\s+[^{}]{0,120}\bFunction\b/.test(source);
  const constructors = /\bFunction\s*\(/.test(source);
  const wantsImports = constructors && source.includes("import(");
  const evalImport = /\beval\s*\(\s*['"\x60]\s*require\(/.test(source);
  const loose =
    /\bthis(?:\.\w+\s*=|\s*\[)/.test(source) &&
    /\b(?:require|exports)\b/.test(source) &&
    !/['"]use strict['"]/.test(source);
  const wantsOptions =
    options &&
    /(?:\.(?:requiredOption|option|add_argument|argument)|\bparseArgs)\s*\(/.test(source);
  if (
    source.length > 8 << 20 ||
    !(
      legacy ||
      lazy ||
      wrapped ||
      inspectWrites ||
      dynamicFiles ||
      wantsCalls ||
      wantsOptions ||
      constructors ||
      evalImport ||
      loose ||
      umd
    )
  )
    return source;
  let ast;
  try {
    ast = parse(source, {
      ecmaVersion: "latest",
      sourceType: "module",
      allowReturnOutsideFunction: true,
      allowHashBang: true,
    });
  } catch {
    // Parsing optional metadata must not make an otherwise valid build fail.
    return source;
  }
  const changes = [];
  if (lazy) lazyImports(ast.body, changes);
  if (wrapped) moduleWrappers(ast, changes);
  if (inspectWrites) writes.push(...writtenArguments(ast));
  if (legacy && !ast.body.some((n) => /^(?:Import|Export)/.test(n.type)))
    localInitializers(ast, changes);
  const cjs = loose && !ast.body.some((n) => /^(?:Import|Export)/.test(n.type));
  // A direct call in a top-level CommonJS initializer also used the global
  // receiver before linking. Only adjust unshadowed declarations in this file.
  if (cjs) {
    const globals = new Set(
      ast.body
        .filter((n) => n.type === "FunctionDeclaration" && fnUsesThis(n))
        .map((n) => n.id.name),
    );
    for (const stmt of ast.body) {
      if (stmt.type !== "VariableDeclaration") continue;
      for (const { init } of stmt.declarations) {
        if (init?.type !== "CallExpression" || !globals.has(init.callee.name)) continue;
        changes.push({ start: init.callee.end, end: init.callee.end, code: ".bind(globalThis)" });
      }
    }
  }
  const bridged = new Set();
  const calls = new Map();
  if (wantsImports)
    walk(ast, (node) => {
      if (node.type !== "CallExpression" || node.callee.type !== "Identifier") return;
      const arg = literal(node.arguments[0]);
      if (typeof arg !== "string" || !/^\.\.?\//.test(arg)) return;
      if (!calls.has(node.callee.name)) calls.set(node.callee.name, new Set());
      calls.get(node.callee.name).add(arg);
    });
  walk(ast, (node) => {
    if (dynamicFiles && node.type === "ImportExpression" && node.source.type === "Identifier")
      changes.push({ start: node.start, end: node.start + 6, code: "globalThis.importWorkspace" });
    if (umd) {
      const mapped = commonLoader(node);
      if (mapped) changes.push(mapped);
    }
    // ESM bundles are strict. A bare call of a legacy CJS wrapper had the
    // global receiver in Node. Keep that receiver only for a non-strict IIFE.
    if (
      cjs &&
      node.type === "CallExpression" &&
      node.callee.type === "FunctionExpression" &&
      fnUsesThis(node.callee)
    ) {
      changes.push({ start: node.callee.end, end: node.callee.end, code: ".bind(globalThis)" });
    }
    if (evalImport) {
      const value = fixedImport(node);
      if (value) changes.push(value);
    }
    if (wantsOptions && positions) positional(node, positions);
    if (wantsOptions && options.length < 512) {
      const row = declaration(node);
      if (row) options.push(row);
      else parseArgsOptions(node, options);
    }
    if ((wantsCalls && node.superClass) || (wantsImports && node.type === "VariableDeclarator")) {
      try {
        const change = node.superClass ? callable(node) : importBridge(node, calls);
        if (change) {
          changes.push(change);
          if (!node.superClass) bridged.add(change.start);
        }
      } catch {
        // Preserve the original declaration when its body needs sloppy mode.
      }
    }
    if (constructors && functionConstructor(node) && !bridged.has(node.start)) {
      try {
        const fixed = constantFunction(node);
        if (fixed && !fixed.parts.some((p) => p.includes("import("))) {
          changes.push({ start: node.start, end: node.end, code: fixed.source });
        }
      } catch {
        // Variable or non-strict source stays subject to the page CSP.
      }
    }
  });
  for (const { start, end, code } of changes.sort((a, b) => b.start - a.start))
    source = source.slice(0, start) + code + source.slice(end);
  return source;
};
