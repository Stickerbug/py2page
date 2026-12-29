// Only swap the in-memory filesystem after Git and the subsequent status read succeed.
let active;
let pending;
function refName(name) {
  if (
    typeof name !== "string" ||
    !/^[a-zA-Z0-9_][a-zA-Z0-9_./-]{0,119}$/.test(name) ||
    name.includes("..") ||
    name === "HEAD" ||
    name.split("/").some((s) => !s || s.startsWith(".") || s.endsWith(".") || s.endsWith(".lock"))
  )
    fail("Invalid branch name");
  return name;
}
function identity(name, email) {
  if (!name?.trim() || /[<>\r\n\0]/.test(name) || !/^[^<>\s\0]+@[^<>\s\0]+$/.test(email))
    fail("Enter an author name and email");
  return { name: name.trim(), email: email.trim() };
}
async function status(opts) {
  const branch = await git.currentBranch(opts);
  const branches = await git.listBranches(opts);
  const remotes = await git.listBranches({ ...opts, remote: "origin" });
  const rows = await git.statusMatrix(opts);
  const files = rows.map(([path, h, w, s]) => ({
    path,
    exists: !!w,
    tracked: !!h,
    staged: h !== s,
    modified: w !== s,
  }));
  const head = branches.includes(branch) ? await git.resolveRef({ ...opts, ref: "HEAD" }) : null;
  const log = head
    ? (await git.log({ ...opts, depth: 60 })).map(({ oid, commit }) => ({
        oid,
        message: commit.message.trim().slice(0, 1000),
        name: commit.author.name,
        when: commit.author.timestamp,
        parents: commit.parent.length,
      }))
    : [];
  const remoteRefs = [];
  for (const name of remotes.filter((n) => n !== "HEAD").slice(0, 60))
    remoteRefs.push({
      name,
      oid: await git.resolveRef({ ...opts, ref: "refs/remotes/origin/" + name }),
    });
  const url = await git.getConfig({ ...opts, path: "remote.origin.url" });
  const github = githubLimits ? await githubStatus(opts, head) : null;
  return { branch, branches, files, head, log, remoteRefs, url, bytes: opts.fs.size(), github };
}
async function stage(opts, path) {
  const key = full(path);
  if (opts.fs.entries.has(key)) await git.add({ ...opts, filepath: path });
  else await git.remove({ ...opts, filepath: path });
}
async function clean(opts) {
  const rows = await git.statusMatrix(opts);
  if (rows.some(([, h, w, s]) => w !== h || h !== s)) fail("dirty");
}
async function run(req, signal) {
  const { op, path } = req;
  if (githubLimits && op === "gh-list") return listFilesOnGitHub(req, signal);
  const fresh = ["init", "restore", "clone", "demo", "gh-open"].includes(op);
  const fs = memoryFS(fresh ? null : active);
  const opts = { fs, dir: root };
  let note = "";
  if (op === "backup") return { zip: backup(fs) };
  if (op === "read") {
    const head = await git.resolveRef({ ...opts, ref: "HEAD" }).catch(() => "");
    const link = githubLimits && req.forPublish && readLink(fs);
    const read = async (oid) =>
      oid
        ? git
            .readBlob({ ...opts, oid, filepath: checkPath(path) })
            .then((result) => result.blob)
            .catch((error) => {
              if (error.code !== "NotFoundError") throw error;
            })
        : undefined;
    const file = link ? await read(head) : fs.entries.get(full(path))?.bytes;
    const old = await read(link ? link.local : head);
    if ([file, old].some((b) => b && (b.includes(0) || b.length > 512 * 1024)))
      return { binary: true, size: file?.length ?? 0 };
    try {
      const decode = (b) =>
        new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(b || new Uint8Array());
      return { text: decode(file), original: decode(old), exists: !!file };
    } catch {
      return { binary: true, size: file?.length ?? 0 };
    }
  }
  if (githubLimits && op.startsWith("gh-")) {
    note = await githubAction(opts, req, signal);
  } else if (fresh && op !== "clone") {
    await git.init({ ...opts, defaultBranch: refName(req.branch || "main") });
    if (op === "demo") {
      const author = {
        name: "Demo",
        email: "demo@example.invalid",
        timestamp: 1704103200,
        timezoneOffset: 0,
      };
      for (const [path, text] of Object.entries(req.initial)) {
        fs.write(full(path), text);
        await stage(opts, path);
      }
      await git.commit({ ...opts, message: req.initialMessage, author, committer: author });
      for (const [path, text] of Object.entries(req.changes)) fs.write(full(path), text);
    } else if (op === "restore") {
      restore(fs, req.zip);
      if (githubLimits && !readLink(fs)) fail("foreignBackup");
      await git.walk({
        ...opts,
        trees: [git.STAGE()],
        map: async (path, [item]) => {
          if (path === "." || !item || (await item.type()) !== "blob") return;
          const file = fs.entries.get(full(path));
          if (file?.bytes && (await item.mode()) === 0o100755)
            fs.write(full(path), file.bytes, 0o100755);
        },
      });
    }
  } else if (op === "edit") {
    if (!req.overwrite && fs.entries.has(full(path))) fail("File already exists");
    fs.write(full(path), req.text);
  } else if (op === "upload") {
    for (const file of req.files) fs.write(full(file.path), file.bytes);
  } else if (op === "rename") {
    const dest = full(req.destination);
    const entry = fs.entries.get(full(path));
    if (!entry?.bytes || fs.entries.has(dest)) fail("renameConflict");
    fs.write(dest, entry.bytes, entry.mode);
    await fs.promises.unlink(full(path));
    if (!(await git.statusMatrix(opts)).some((row) => row[0] === req.destination))
      fail("ignoredPath");
  } else if (op === "remove") {
    await fs.promises.unlink(full(path));
  } else if (op === "add") {
    if (path) await stage(opts, path);
    else for (const [p, , w, s] of await git.statusMatrix(opts)) if (w !== s) await stage(opts, p);
  } else if (op === "unstage") {
    await git.resetIndex({ ...opts, filepath: checkPath(path) });
  } else if (op === "commit") {
    if (!req.message?.trim()) fail("message");
    if (!(await git.statusMatrix(opts)).some(([, h, , s]) => h !== s)) fail("nothing");
    note = await git.commit({
      ...opts,
      message: req.message.trim(),
      author: identity(req.name, req.email),
    });
  } else if (op === "branch") {
    await git.branch({ ...opts, ref: refName(req.branch), checkout: !!req.switch });
  } else if (op === "checkout") {
    await clean(opts);
    await git.checkout({ ...opts, ref: refName(req.branch) });
  } else if (op === "merge") {
    await clean(opts);
    const ours = await git.currentBranch(opts);
    const merged = await git.merge({
      ...opts,
      ours,
      theirs: refName(req.branch),
      author: identity(req.name, req.email),
      abortOnConflict: true,
    });
    await git.checkout({ ...opts, ref: ours, force: true });
    note = merged.oid;
  } else if (["fetch", "clone", "push", "pull"].includes(op) && gitOrigin && !githubLimits) {
    const { url, http } = smartHTTP(gitOrigin, req.repo, req.token, signal);
    const ref = refName(req.branch);
    const network = { ...opts, url, http, remote: "origin", ref, singleBranch: true };
    if (op === "clone") {
      await git.clone(network);
    } else {
      const old = await git.getConfig({ ...opts, path: "remote.origin.url" });
      if (old && old !== url) fail("remoteMismatch");
      if (!old) await git.addRemote({ ...opts, remote: "origin", url });
      if (op === "fetch") {
        const result = await git.fetch({ ...network, remoteRef: ref });
        note = result.fetchHead;
      } else {
        if (ref !== (await git.currentBranch(opts))) fail("branchMismatch");
        if (op === "pull") {
          await clean(opts);
          await git.fastForward({ ...network, remoteRef: ref });
        } else {
          const result = await git.push({ ...network, remoteRef: ref, force: false });
          if (!result.ok) fail("Push rejected");
          note = await git.resolveRef({ ...opts, ref: "HEAD" });
        }
      }
    }
  } else if (op !== "status") fail("Unsupported operation");
  const summary = await status(opts);
  if (signal.aborted) fail("cancelled");
  active = fs;
  return { summary, note };
}
self.onmessage = async ({ data }) => {
  if (data.op === "cancel") {
    pending?.abort();
    return;
  }
  if (pending) return;
  pending = new AbortController();
  const timer = setTimeout(() => pending?.abort(), gitTimeout);
  try {
    self.postMessage(await run(data, pending.signal));
  } catch (error) {
    const msg = error.code === "MergeConflictError" ? "conflict" : error.message;
    const cancelled = pending.signal.aborted;
    pending.abort();
    self.postMessage({
      error: cancelled ? "cancelled" : String(msg || error).slice(0, 400),
    });
  } finally {
    clearTimeout(timer);
    pending = null;
  }
};
