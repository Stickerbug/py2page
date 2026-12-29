// A selected set of files is a real *local* Git repository. The server-side
// commit and tree are immutable anchors, independent of local commit IDs.
const linkPath = root + "/.git/py2page-github.json";
let catalog;
function objectID(oid) {
  if (typeof oid !== "string" || !/^[0-9a-f]{40}$/.test(oid)) fail("invalidResponse");
  return oid;
}
function projectName(value) {
  if (typeof value !== "string" || !/^[\w-][\w.-]*\/[\w-][\w.-]*$/.test(value)) fail("badProject");
  return value;
}
function branchPath(name) {
  return refName(name).split("/").map(encodeURIComponent).join("/");
}
function readLink(fs) {
  const item = fs.entries.get(linkPath);
  if (!item) return;
  const link = JSON.parse(decoder.decode(item.bytes));
  if (link.version !== 1 || link.origin !== gitOrigin || typeof link.all !== "boolean")
    fail("foreignBackup");
  return {
    version: 1,
    origin: gitOrigin,
    repo: projectName(link.repo),
    branch: refName(link.branch),
    base: objectID(link.base),
    tree: objectID(link.tree),
    local: objectID(link.local),
    all: link.all,
  };
}
function saveLink(fs, link) {
  fs.write(linkPath, JSON.stringify({ version: 1, origin: gitOrigin, ...link }));
}
function githubAPI(repo, token, signal) {
  const rootURL = gitOrigin + "/repos/" + projectName(repo);
  const headers = { Accept: "application/vnd.github+json" };
  if (token) headers.Authorization = "Bearer " + token;
  return async (path = "", method = "GET", body) => {
    const params = {
      method,
      signal,
      headers: { ...headers },
      cache: "no-store",
      credentials: "omit",
      redirect: "error",
      referrerPolicy: "no-referrer",
    };
    if (body) {
      params.headers["Content-Type"] = "application/json";
      params.body = JSON.stringify(body);
    }
    const response = await fetch(rootURL + path, params);
    if (!response.ok) {
      await response.body?.cancel();
      if (
        response.status === 429 ||
        (response.status === 403 && response.headers.get("x-ratelimit-remaining") === "0")
      )
        fail("rateLimit");
      if (path.startsWith("/git/refs") && [409, 422].includes(response.status)) fail("rejectedRef");
      fail("HTTP " + response.status);
    }
    const reader = response.body?.getReader();
    if (!reader) fail("invalidResponse");
    const utf8 = new TextDecoder();
    let text = "",
      length = 0;
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      if ((length += value.length) > 8 * 1024 * 1024) {
        await reader.cancel();
        fail("responseLimit");
      }
      text += utf8.decode(value, { stream: true });
    }
    return JSON.parse(text + utf8.decode());
  };
}
async function readTip(api, branch) {
  const data = await api("/git/ref/heads/" + branchPath(branch));
  if (data.ref !== "refs/heads/" + branch || data.object?.type !== "commit")
    fail("invalidResponse");
  return objectID(data.object.sha);
}
async function remoteTree(api, base) {
  const commit = await api("/git/commits/" + objectID(base));
  if (commit.sha !== base) fail("invalidResponse");
  return treeEntries(api, objectID(commit.tree?.sha));
}
async function treeEntries(api, tree) {
  const data = await api("/git/trees/" + tree + "?recursive=1");
  if (data.truncated || data.tree?.length > 20000) fail("truncatedTree");
  if (data.truncated !== false || data.sha !== tree || !Array.isArray(data.tree))
    fail("invalidResponse");
  const entries = new Map();
  const available = [];
  let skipped = 0;
  for (const entry of data.tree) {
    const { path, type, mode, size } = entry;
    if (typeof path !== "string" || !path || entries.has(path)) fail("invalidResponse");
    const sha = objectID(entry.sha);
    entries.set(path, { path, type, mode, size, sha });
    if (type === "tree") continue;
    if (
      type !== "blob" ||
      !["100644", "100755"].includes(mode) ||
      !Number.isSafeInteger(size) ||
      size < 0 ||
      size > githubLimits.fileBytes
    ) {
      skipped++;
      continue;
    }
    try {
      checkPath(path);
    } catch {
      skipped++;
      continue;
    }
    available.push({ path, size });
  }
  return { tree, entries, available, skipped };
}
async function listFilesOnGitHub(req, signal) {
  const repo = projectName(req.repo);
  const api = githubAPI(repo, req.token, signal);
  const branch = refName(req.branch || (await api()).default_branch);
  const base = await readTip(api, branch);
  const { tree, entries, available, skipped } = await remoteTree(api, base);
  const info = { repo, branch, base, tree, files: available, skipped };
  catalog = { info, entries };
  return { listing: info };
}
// Re-read committed trees rather than working files. Unstaged or staged-only
// bytes must never be included in a remote write.
async function localFiles(opts, oid) {
  const files = new Map();
  let count = 0;
  async function collect(tree, prefix) {
    for (const item of (await git.readTree({ ...opts, oid: tree })).tree) {
      if (++count > maxFiles) fail("tooMany");
      const path = checkPath(prefix + item.path);
      if (item.type === "tree") await collect(item.oid, path + "/");
      else if (item.type === "blob" && ["100644", "100755"].includes(item.mode))
        files.set(path, { path, sha: objectID(item.oid), mode: item.mode });
      else fail("unsupportedFile");
    }
  }
  await collect(oid, "");
  return files;
}
function differences(before, after) {
  const changes = [];
  for (const path of new Set([...before.keys(), ...after.keys()])) {
    const a = before.get(path),
      b = after.get(path);
    if (a?.sha !== b?.sha || a?.mode !== b?.mode)
      changes.push({
        path,
        mode: (b || a).mode,
        sha: b?.sha || null,
        kind: !b ? "D" : !a ? "A" : "M",
      });
  }
  return changes;
}
async function githubStatus(opts, head) {
  const link = readLink(opts.fs);
  if (!link) return null;
  if (!head) fail("foreignBackup");
  const changes =
    link.local === head
      ? []
      : differences(await localFiles(opts, link.local), await localFiles(opts, head));
  return { ...link, changes };
}
function checkLimits(files) {
  if (
    files.length > githubLimits.maxPaths ||
    files.some((f) => f.size > githubLimits.fileBytes) ||
    files.reduce((n, f) => n + f.size, 0) > githubLimits.totalBytes
  )
    fail("selectionLimit");
}
async function verifiedBlob(api, entry) {
  const data = await api("/git/blobs/" + entry.sha);
  if (data.encoding !== "base64" || data.sha !== entry.sha || typeof data.content !== "string")
    fail("invalidResponse");
  const bytes = Buffer.from(data.content, "base64");
  if (bytes.length !== entry.size || (await git.hashBlob({ object: bytes })).oid !== entry.sha)
    fail("invalidBlob");
  return bytes;
}
function progress(done, total) {
  self.postMessage({ progress: { done, total } });
}
async function snapshotFiles(opts, api, files, previous, link) {
  checkLimits(files);
  const wanted = new Set(files.map((f) => f.path));
  for (const path of previous.keys())
    if (!wanted.has(path)) {
      await opts.fs.promises.unlink(full(path));
      await git.remove({ ...opts, filepath: path });
    }
  const changed = files.filter(
    (f) => previous.get(f.path)?.sha !== f.sha || previous.get(f.path)?.mode !== f.mode,
  );
  // Bound in-flight body buffers and the number of concurrent API requests.
  for (let n = 0; n < changed.length; n += 3) {
    const group = changed.slice(n, n + 3);
    const blobs = await Promise.all(group.map((f) => verifiedBlob(api, f)));
    for (const [i, f] of group.entries()) {
      opts.fs.write(full(f.path), blobs[i], parseInt(f.mode, 8));
      await git.add({ ...opts, filepath: f.path, force: true });
    }
    progress(n + group.length, changed.length);
  }
  const local = await git.commit({
    ...opts,
    message: "Snapshot " + link.repo + " @ " + link.base.slice(0, 10),
    author: { name: "Local snapshot", email: "snapshot@example.invalid" },
  });
  const recorded = await localFiles(opts, local);
  if (
    recorded.size !== files.length ||
    files.some((f) => recorded.get(f.path)?.sha !== f.sha || recorded.get(f.path)?.mode !== f.mode)
  )
    fail("invalidBlob");
  saveLink(opts.fs, { ...link, local });
}
async function openFiles(opts, req, signal) {
  if (!catalog || req.base !== catalog.info.base) fail("reloadTree");
  const { info, entries } = catalog;
  const { repo, branch, base, tree } = info;
  const selected = new Set(req.paths);
  const files = info.files.filter((f) => selected.has(f.path)).map((f) => entries.get(f.path));
  if (!files.length || files.length !== selected.size) fail("selectionLimit");
  await git.init({ ...opts, defaultBranch: "workspace" });
  await snapshotFiles(opts, githubAPI(repo, req.token, signal), files, new Map(), {
    repo,
    branch,
    base,
    tree,
    all: !info.skipped && files.length === info.files.length,
  });
  catalog = null;
  return base;
}
async function refreshFiles(opts, api, link, head) {
  await clean(opts);
  if (link.local !== head && (await githubStatus(opts, head)).changes.length)
    fail("pendingChanges");
  const base = await readTip(api, link.branch);
  if (base === link.base) return base;
  const previous = await localFiles(opts, head);
  const { tree, entries, available, skipped } = await remoteTree(api, base);
  const selected = available
    .filter((f) => link.all || previous.has(f.path))
    .map((f) => entries.get(f.path));
  if (
    (link.all && skipped) ||
    [...previous.keys()].some((path) => entries.has(path) && !selected.some((f) => f.path === path))
  )
    fail("unsupportedFile");
  await snapshotFiles(opts, api, selected, previous, { ...link, base, tree });
  return base;
}

// Never replace a remote file that was outside the selected snapshot. An
// addition also has to be clear of file/directory prefix collisions.
function verifyBase(before, changes, entries) {
  for (const change of changes) {
    const path = change.path;
    const original = before.get(path);
    const remote = entries.get(path);
    if (original) {
      if (
        !remote ||
        remote.type !== "blob" ||
        original.sha !== remote.sha ||
        original.mode !== remote.mode
      )
        fail("changedBase");
    } else {
      if (remote) fail("pathConflict", path);
      const parts = path.split("/");
      for (let i = 1; i < parts.length; i++) {
        const parent = entries.get(parts.slice(0, i).join("/"));
        if (parent && parent.type !== "tree") fail("pathConflict", path);
      }
    }
  }
}
async function publishFiles(opts, api, link, head, req) {
  const branch = refName(req.newBranch || link.branch);
  const create = !!req.newBranch;
  if (create && branch === link.branch) fail("branchExists");
  if (!req.token) fail("tokenRequired");
  if (!req.message?.trim()) fail("message");
  const before = await localFiles(opts, link.local);
  const after = await localFiles(opts, head);
  const changes = differences(before, after);
  if (!changes.length) fail("nothing");
  if (changes.length > githubLimits.maxPaths || after.size > githubLimits.maxPaths)
    fail("selectionLimit");
  if (!create && (await readTip(api, link.branch)) !== link.base) fail("changedBase");
  const { tree, entries } = await remoteTree(api, link.base);
  if (tree !== link.tree) fail("changedBase");
  verifyBase(before, changes, entries);
  const blobs = new Map();
  const files = [];
  for (const file of after.values()) {
    const data = await git.readBlob({ ...opts, oid: file.sha });
    files.push({ size: data.blob.length });
    if (before.get(file.path)?.sha !== file.sha) blobs.set(file.sha, data.blob);
  }
  checkLimits(files);
  let done = 0;
  for (const [sha, bytes] of blobs) {
    const result = await api("/git/blobs", "POST", {
      encoding: "base64",
      content: Buffer.from(bytes).toString("base64"),
    });
    if (result.sha !== sha) fail("invalidBlob");
    progress(++done, blobs.size + 3);
  }
  const items = changes.map(({ path, mode, sha }) => ({ path, mode, sha, type: "blob" }));
  const result = await api("/git/trees", "POST", { base_tree: tree, tree: items });
  const nextTree = objectID(result.sha);
  // Verify the full leaf set before changing the branch, including symlinks
  // and submodules the user didn't open. Directory IDs change with children.
  const expected = new Map(entries);
  for (const item of items) {
    if (item.sha === null) expected.delete(item.path);
    else expected.set(item.path, item);
  }
  const actual = (await treeEntries(api, nextTree)).entries;
  const leaves = (map) => new Map([...map].filter(([, f]) => f.type !== "tree"));
  if (differences(leaves(expected), leaves(actual)).length) fail("unexpectedTree");
  progress(++done, blobs.size + 3);
  const commit = await api("/git/commits", "POST", {
    message: req.message.trim(),
    tree: nextTree,
    parents: [link.base],
  });
  const base = objectID(commit.sha);
  if (
    commit.tree?.sha !== nextTree ||
    commit.parents?.length !== 1 ||
    commit.parents[0].sha !== link.base
  )
    fail("invalidResponse");
  progress(++done, blobs.size + 3);
  // The final ref operation is the only publication point. GitHub rejects
  // non-fast-forward updates. A new branch is created with POST only.
  if (!create && (await readTip(api, link.branch)) !== link.base) fail("changedBase");
  let ref;
  try {
    ref = create
      ? await api("/git/refs", "POST", { ref: "refs/heads/" + branch, sha: base })
      : await api("/git/refs/heads/" + branchPath(branch), "PATCH", { sha: base, force: false });
    if (ref.ref !== "refs/heads/" + branch || ref.object?.sha !== base) fail("unknownRef");
  } catch (e) {
    if (e.message === "rejectedRef" || /^HTTP 4/.test(e.message)) throw e;
    fail("unknownRef");
  }
  saveLink(opts.fs, { ...link, base, local: head, tree: nextTree, branch });
  return base;
}
async function githubAction(opts, req, signal) {
  if (req.op === "gh-open") return openFiles(opts, req, signal);
  const link = readLink(opts.fs);
  if (!link) fail("foreignBackup");
  const api = githubAPI(link.repo, req.token, signal);
  if (req.op === "gh-check") return readTip(api, link.branch);
  const head = await git.resolveRef({ ...opts, ref: "HEAD" });
  if (req.op === "gh-pull") return refreshFiles(opts, api, link, head);
  if (req.op === "gh-publish") return publishFiles(opts, api, link, head, req);
  fail("Unsupported operation");
}
