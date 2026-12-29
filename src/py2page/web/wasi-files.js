// Worker-only WASI filesystem. Browser File objects are immutable snapshots.
// Never pass a host handle or a persistent mount to the guest.
const workspaceBytes = 32 * 1024 * 1024;
const workspaceCount = 1024;
function checkName(name) {
  const parts = name.split("/");
  if (
    parts.length > 32 ||
    encodeText.encode(name).length > 1024 ||
    parts.some(
      (p) =>
        !p ||
        p === "." ||
        p === ".." ||
        /[\\:\x00-\x1f\x7f]/.test(p) ||
        encodeText.encode(p).length > 255,
    )
  )
    throw Error("Invalid workspace path: " + name.slice(0, 200));
}

// The shim normally allocates first, even for sparse writes. Enforce the
// ceiling before growing an array. Every job runs in a fresh worker realm.
function boundGrowth({ OpenFile }) {
  let growth = 0;
  function charge(file, end) {
    if (end < 0n || end > BigInt(workspaceBytes)) throw Error("File exceeds 32 MiB");
    growth += Math.max(0, Number(end - file.size));
    if (growth > workspaceBytes) throw Error("Workspace write budget exceeded");
  }
  const ends = {
    fd_allocate(offset, length) {
      return offset + length;
    },
    fd_filestat_set_size(size) {
      return size;
    },
    fd_write(bytes) {
      return this.file_pos + BigInt(bytes.length);
    },
    fd_pwrite(bytes, offset) {
      return offset + BigInt(bytes.length);
    },
  };
  for (const [name, end] of Object.entries(ends)) {
    const method = OpenFile.prototype[name];
    OpenFile.prototype[name] = function (...args) {
      charge(this.file, end.apply(this, args));
      return method.apply(this, args);
    };
  }
}

async function createWorkspace(glue, inputs) {
  const { Directory, File, PreopenDirectory } = glue;
  if (inputs.length > workspaceCount) throw Error("Choose 1 to 1024 files");
  const before = new Map();
  if (
    inputs.reduce((sum, item) => sum + (item.bytes?.byteLength ?? item.blob.size), 0) >
    workspaceBytes
  )
    throw Error("Input exceeds 32 MiB");
  const root = new PreopenDirectory("/", new Map());
  // Limit in-flight File reads while keeping the selected directory order.
  for (let i = 0; i < inputs.length; i += 16) {
    const batch = inputs.slice(i, i + 16);
    const buffers = await Promise.all(batch.map(({ blob, bytes }) => bytes ?? blob.arrayBuffer()));
    for (const [index, { path }] of batch.entries()) {
      checkName(path);
      const parts = path.split("/"),
        name = parts.pop();
      let folder = root.dir;
      for (const part of parts) {
        if (!folder.contents.has(part)) {
          const child = new Directory(new Map());
          child.parent = folder;
          folder.contents.set(part, child);
        }
        folder = folder.contents.get(part);
        if (!(folder instanceof Directory)) throw Error("Conflicting path: " + path);
      }
      if (folder.contents.has(name)) throw Error("Duplicate path: " + path);
      const bytes =
        buffers[index] instanceof Uint8Array ? buffers[index] : new Uint8Array(buffers[index]);
      before.set(path, bytes);
      folder.contents.set(name, new File(bytes));
    }
  }
  boundGrowth(glue);
  return { root, before };
}

function sameContents(a, b) {
  if (!a || a.length !== b.length) return false;
  for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return false;
  return true;
}

function changedFiles({ root, before }) {
  const found = [],
    visited = new Set();
  let count = 0,
    size = 0;
  function walk(dir, prefix) {
    if (visited.has(dir)) throw Error("Cyclic output directory");
    visited.add(dir);
    for (const [leaf, node] of dir.contents) {
      if (++count > 8192) throw Error("Too many filesystem entries");
      const name = prefix + leaf;
      checkName(name);
      if (node.contents) {
        walk(node, name + "/");
        continue;
      }
      const old = before.get(name),
        bytes = node.data;
      before.delete(name);
      if (sameContents(old, bytes)) continue;
      size += bytes.length;
      if (found.length >= workspaceCount || size > maxOutput)
        throw Error("Results exceed 1024 files or 16 MiB");
      // Do not transfer the same buffer twice if the guest makes a hard link.
      found.push({ name, bytes: bytes.slice() });
    }
  }
  walk(root.dir, "");
  return {
    files: found.sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0)),
    removed: before.size,
  };
}

function workspaceResult({ files, removed, output, logs, rc }, stdout) {
  if (rc && !files.length && !output.length && logs) throw Error(logs);
  if (output.length) {
    let name = stdout,
      i = 1;
    while (files.some((f) => f.name === name)) name = "stdout-" + i++ + ".txt";
    checkName(name);
    files.push({ name, bytes: output });
  }
  if (files.reduce((n, f) => n + f.bytes.length, 0) > maxOutput)
    throw Error("Combined result exceeds 16 MiB");
  let zip;
  if (files.length > 1) {
    const entries = Object.create(null);
    const names = new Set();
    for (const { name, bytes } of files) {
      const key = name.normalize("NFC").toLowerCase();
      if (names.has(key) || name.split("/").some((s) => /[ .]$/.test(s) || s === "__proto__"))
        throw Error("Conflicting archive path: " + name);
      names.add(key);
      entries[name] = bytes;
    }
    zip = archiveTools.zipSync(entries, { level: 1, mtime: new Date(2000, 0, 1) });
  }
  const transfers = files.map((f) => f.bytes.buffer);
  if (zip) transfers.push(zip.buffer);
  self.postMessage({ files, zip, rc, removed, logs: logs.slice(0, 64000) }, transfers);
}
