// isomorphic-git expects a subset of node:fs. Paths never reach the OS.
// Entries are immutable, so a failed operation can drop its map and roll back.
const root = "/project";
const encoder = new TextEncoder();
const decoder = new TextDecoder();
const maxBytes = 32 * 1024 * 1024;
const maxFiles = 4000;
const fail = (code, name = "") => {
  throw Object.assign(new Error(code + (name ? ": " + name : "")), { code });
};
function checkPath(s, internal = false) {
  if (
    !s ||
    s.length > 512 ||
    s.split("/").length > 40 ||
    s
      .split("/")
      .some(
        (p) =>
          !p ||
          p === "." ||
          p === ".." ||
          /[\\:\0-\x1f]|[. ]$/.test(p) ||
          ["__proto__", "constructor", "prototype"].includes(p) ||
          (!internal && /^\.git$/i.test(p)),
      )
  )
    fail("Invalid path", s);
  return s;
}
function full(name) {
  return root + "/" + checkPath(name);
}
function validKey(key) {
  if (key === root + "/.") return root;
  if (key === root || key === "/") return key;
  if (typeof key !== "string" || !key.startsWith(root + "/")) fail("ENOENT", key);
  checkPath(key.slice(root.length + 1), true);
  return key;
}
function parentKey(s) {
  return s.slice(0, s.lastIndexOf("/")) || "/";
}
function memoryFS(previous) {
  const entries = new Map(previous?.entries);
  let total = previous?.size() || 0;
  let clock = previous?.clock() || Date.now();
  function entry(key) {
    return entries.get(validKey(key)) ?? fail("ENOENT", key);
  }
  function put(key, bytes, mode = 0o100644) {
    const prev = entries.get(validKey(key));
    if (prev && (prev.bytes === null) !== (bytes === null)) fail("EISDIR", key);
    if (key !== "/" && entry(parentKey(key)).bytes !== null) fail("ENOTDIR", key);
    const size = total + (bytes?.length || 0) - (prev?.bytes?.length || 0);
    if (size > maxBytes || (!prev && entries.size >= maxFiles))
      fail("Repository exceeds 32 MiB or 4,000 entries");
    total = size;
    clock = Math.max(clock + 1, Date.now());
    entries.set(key, { bytes, mode, mtimeMs: clock });
  }
  if (!previous) {
    put("/", null, 0o40755);
    put(root, null, 0o40755);
  }
  function folder(key) {
    if (!entries.has(key)) {
      validKey(key);
      folder(parentKey(key));
      put(key, null, 0o40755);
    }
  }
  function write(key, bytes, mode) {
    validKey(key);
    folder(parentKey(key));
    put(
      key,
      typeof bytes === "string" ? encoder.encode(bytes) : new Uint8Array(bytes),
      mode ?? entries.get(key)?.mode,
    );
  }
  async function stat(key) {
    const { bytes, mode, mtimeMs } = entry(key);
    const dir = bytes === null;
    return {
      mode,
      size: bytes?.length || 0,
      mtimeMs,
      ctimeMs: mtimeMs,
      mtime: new Date(mtimeMs),
      ctime: new Date(mtimeMs),
      dev: 0,
      ino: 0,
      uid: 0,
      gid: 0,
      isFile: () => !dir,
      isDirectory: () => dir,
      isSymbolicLink: () => false,
    };
  }
  const promises = {
    stat,
    lstat: stat,
    async readFile(key, options) {
      const { bytes } = entry(key);
      if (!bytes) fail("EISDIR", key);
      return typeof options === "string" || options?.encoding
        ? decoder.decode(bytes)
        : bytes.slice();
    },
    async writeFile(key, data, options) {
      write(key, data, options?.mode);
    },
    async mkdir(key) {
      if (entries.has(key)) fail("EEXIST", key);
      put(key, null, 0o40755);
    },
    async readdir(key) {
      key = validKey(key);
      if (entry(key).bytes) fail("ENOTDIR", key);
      const names = [];
      for (const k of entries.keys())
        if (k !== key && parentKey(k) === key) names.push(k.slice(k.lastIndexOf("/") + 1));
      return names;
    },
    async unlink(key) {
      if (!entry(key).bytes) fail("EISDIR", key);
      total -= entries.get(key).bytes.length;
      entries.delete(key);
    },
    async rmdir(key) {
      if ((await promises.readdir(key)).length) fail("ENOTEMPTY", key);
      entries.delete(key);
    },
    async readlink() {
      fail("Unsupported symlink");
    },
    async symlink() {
      fail("Unsupported symlink");
    },
  };
  return { promises, entries, write, clock: () => clock, size: () => total };
}

function backup(fs) {
  const files = Object.create(null);
  for (const [key, item] of fs.entries) {
    if (!item.bytes) continue;
    const path = key.slice(root.length + 1);
    files[path] = [item.bytes, { os: 3, attrs: item.mode << 16 }];
  }
  return fflate.zipSync(files, { level: 1, mtime: new Date(2000, 0, 1) });
}
function restore(fs, zip) {
  let size = 0;
  const names = new Set();
  if (zip.length > maxBytes + 1048576) fail("Archive too large");
  const files = fflate.unzipSync(zip, {
    filter(item) {
      const name = checkPath(item.name, true);
      if (names.has(name) || names.size >= maxFiles || (size += item.originalSize) > maxBytes)
        fail("Invalid or oversized archive");
      names.add(name);
      if (name.startsWith(".git/")) {
        if (githubLimits && name === ".git/py2page-github.json") return item.originalSize <= 4096;
        // Recreate config from git.init. Never import hooks, remote URLs or helpers.
        return /^\.git\/(?:HEAD|index|shallow|packed-refs|refs\/(?:heads|remotes|tags)\/.+|objects\/(?:[a-f0-9]{2}\/[a-f0-9]{38}|pack\/pack-[0-9a-f]{40}\.(?:idx|pack)))$/.test(
          name,
        );
      }
      checkPath(name);
      return true;
    },
  });
  if (
    !files[".git/HEAD"] ||
    !/^ref: refs\/heads\/[\w./-]+\n?$/.test(decoder.decode(files[".git/HEAD"]))
  )
    fail("Choose a repository ZIP exported by this app");
  for (const [path, data] of Object.entries(files)) fs.write(root + "/" + path, data);
}
