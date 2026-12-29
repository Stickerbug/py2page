// A bounded POSIX subset of node:fs glob for an in-memory tree. Keep matching
// separate from directory traversal. A filename never becomes executable source.
function patterns(input) {
  const queue = Array.isArray(input) ? [...input] : [input];
  const out = [];
  while (queue.length) {
    if (out.length + queue.length > 64) throw Error("Too many glob patterns");
    const s = queue.pop();
    if (typeof s !== "string" || s.length > 1024 || s.includes("\0"))
      throw TypeError("Expected a short glob string");
    if (s.startsWith("!") || /[?*+@!]\(/.test(s))
      throw Error("Use simple globs with an exclude list");
    const group = /\{([^{}]*,[^{}]*)\}/.exec(s);
    if (!group) {
      out.push(s);
      continue;
    }
    for (const choice of group[1].split(","))
      queue.push(s.slice(0, group.index) + choice + s.slice(group.index + group[0].length));
  }
  return out.reverse();
}

// Match one component with a single backtracking position. Never compile
// repeated '*' into a chain of ambiguous regular expression quantifiers.
function component(pattern) {
  const tokens = [];
  for (let i = 0; i < pattern.length; i++) {
    const ch = pattern[i];
    if (ch === "[") {
      const end = pattern.indexOf("]", i + 1);
      if (end > i + 1) {
        const members = pattern.slice(i + 1, end).replace(/^!/, "^");
        tokens.push(new RegExp("^[" + members + "]$"));
        i = end;
        continue;
      }
    }
    tokens.push(ch);
  }
  return (name) => {
    if (name.startsWith(".") && !pattern.startsWith(".")) return false;
    let i = 0,
      j = 0,
      star = -1,
      restart = 0;
    while (j < name.length) {
      const t = tokens[i];
      if (t === "*") {
        star = i++;
        restart = j;
      } else if (t === "?" || t === name[j] || (t instanceof RegExp && t.test(name[j]))) {
        ++i;
        ++j;
      } else if (star >= 0) {
        i = star + 1;
        j = ++restart;
      } else return false;
    }
    while (tokens[i] === "*") ++i;
    return i === tokens.length;
  };
}

function compile(text) {
  const parts = text.split("/").filter((s) => s && s !== ".");
  if (parts.length > 64) throw Error("Glob is too deep");
  return parts.map((s) => (s === "**" ? null : component(s)));
}

function match(name, parts) {
  let active = new Set([0]);
  const close = () => {
    for (const i of active) if (parts[i] === null) active.add(i + 1);
  };
  close();
  for (const part of name.split("/")) {
    if (!part || part === ".") continue;
    const next = new Set();
    for (const i of active) {
      if (parts[i] === null) {
        if (!part.startsWith(".")) next.add(i);
      } else if (parts[i]?.(part)) next.add(i + 1);
    }
    active = next;
    close();
  }
  return active.has(parts.length);
}

export function installGlob(fs, path, url) {
  path.matchesGlob ??= (file, pattern) =>
    patterns(pattern).some(
      (p) => path.isAbsolute(file) === path.isAbsolute(p) && match(file, compile(p)),
    );
  function globSync(pattern, options = {}) {
    const cwd = options.cwd instanceof URL ? url.fileURLToPath(options.cwd) : options.cwd || ".";
    const isDirent = !!options.withFileTypes;
    const exclude = options.exclude;
    const skip = typeof exclude === "function" ? exclude : null;
    const ignored = exclude && !skip ? patterns(exclude).map(compile) : [];
    const output = new Map();
    let visits = 0;
    for (const item of patterns(pattern)) {
      if (!item) continue;
      const absolute = path.isAbsolute(item);
      const normalized = path.normalize(item);
      const base = absolute ? "/" : cwd;
      const parts = compile(normalized);
      const seen = new Set();
      const dirs = new Map();
      function walk(dir, index, entry, depth) {
        const id = index + ":" + dir;
        if (seen.has(id)) return;
        seen.add(id);
        if (depth > 40 || ++visits > 65536) throw Error("Glob walk exceeded the workspace limit");
        const current = path.resolve(base, dir);
        if (index === parts.length) {
          if (item.endsWith("/") && entry && !entry.isDirectory()) return;
          if (isDirent && !entry) {
            if (!fs.existsSync(current)) return;
            entry = Object.assign(fs.lstatSync(current), {
              name: path.basename(current),
              parentPath: path.dirname(current),
            });
          }
          output.set(dir, isDirent ? entry : dir);
          return;
        }
        if (entry && !entry.isDirectory()) return;
        const test = parts[index];
        if (test === null) walk(dir, index + 1, entry, depth);
        if (!dirs.has(dir)) {
          if (!fs.existsSync(current) || !fs.lstatSync(current).isDirectory()) return;
          dirs.set(dir, fs.readdirSync(current, { withFileTypes: true }));
        }
        for (const child of dirs.get(dir)) {
          if (test ? !test(child.name) : child.name.startsWith(".")) continue;
          const name = path.join(dir, child.name);
          if (isDirent && child.parentPath === undefined) child.parentPath = dir;
          if (skip?.(isDirent ? child : name) || ignored.some((p) => match(name, p))) continue;
          if (test === null && !child.isDirectory()) {
            if (index + 1 === parts.length) walk(name, index + 1, child, depth + 1);
          } else walk(name, index + (test === null ? 0 : 1), child, depth + 1);
        }
      }
      walk(absolute ? "/" : ".", 0, null, 0);
    }
    return [...output.values()];
  }
  fs.globSync ??= globSync;
  fs.glob ??= (pattern, options, callback) => {
    if (typeof options === "function") [options, callback] = [undefined, options];
    if (typeof callback !== "function") throw TypeError("Expected a glob callback");
    queueMicrotask(() => {
      let results;
      try {
        results = globSync(pattern, options);
      } catch (err) {
        return callback(err);
      }
      callback(null, results);
    });
  };
  fs.promises.glob ??= async function* (pattern, options) {
    yield* globSync(pattern, options);
  };
}
