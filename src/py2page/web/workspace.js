// A folder selection is session-only. Keep immutable File handles on the page,
// send them by structured clone, and read file bodies in the worker on demand.
let selection = [],
  folderTitle = "",
  folderRevision = 0,
  folderPending = false;
let folderBinding;
function resetFolder(restore = false) {
  const field = spec.fields.find((item) => item.kind === "folder");
  // A Python page can mix folder tasks with independent single-file tasks.
  spec.workspace = !!field;
  if (!field) return;
  const binding = JSON.stringify([field.mount, field.tree, field.expand, field.strip]);
  if (restore && binding === folderBinding) return;
  folderBinding = binding;
  folderRevision++;
  folderPending = false;
  const prefix = field.strip ?? (field.mount ? field.mount + "/" : "");
  selection = (field.tree ?? Object.keys(bundle.samples))
    .filter((p) => Object.hasOwn(bundle.samples, p))
    .map((path) => ({
      path: field.tree && prefix && path.startsWith(prefix) ? path.slice(prefix.length) : path,
      blob: new Blob([decode(bundle.samples[path])]),
    }));
  folderTitle = selection.length ? t("Sample folder", "示例文件夹") : "";
}
function folderSize() {
  return (
    selection.length +
    t(" files", " 个文件") +
    " · " +
    byteSize(selection.reduce((n, item) => n + item.blob.size, 0))
  );
}
function folderArgs(field, argv, inputs, validate) {
  if (validate && (folderPending || !selection.length))
    throw Error(t("Choose files or a folder first.", "请先选择文件或文件夹。"));
  const base = field.mount ? field.mount + "/" : "";
  if (validate || field.expand)
    for (const item of selection) {
      const path = base + item.path;
      if (validate) inputs.push({ path, blob: item.blob });
      // "./" makes a leading hyphen an ordinary filename, even for getopt.
      if (field.expand) argv.push(field.plainNames && !path.startsWith("-") ? path : "./" + path);
    }
  if (!field.expand && !field.implicit) argv.push(field.value);
}
function addFolder(field, wrap) {
  const dir = el("input"),
    picker = el("input");
  for (const input of [dir, picker]) {
    input.hidden = true;
    input.multiple = true;
    input.type = "file";
  }
  dir.setAttribute("webkitdirectory", "");
  dir.name = "directory";
  picker.name = "files";
  const head = el("div", "row filelabel");
  const choose = button(t("Choose files", "选择多个文件"), () => picker.click(), "quiet");
  choose.prepend(icon("plus", 15));
  const heading = field.projectFolder
    ? t("Project folder", "项目文件夹")
    : field.mount && field.tree
      ? t("Folder", "文件夹") + " · " + field.mount
      : t("Source files", "输入文件");
  head.append(el("span", "label", heading), choose);
  const drop = button("", () => dir.click(), "drop folder-drop");
  const title = el("strong"),
    hint = el("span"),
    meta = el("span", "meta");
  meta.append(title, hint);
  drop.append(icon("folder", 26), meta, icon("swap", 18));
  const details = el("div", "row folder-note");
  const clear = button(t("Clear", "清空"), () => replace([], "", true), "quiet");
  details.append(
    el("span", "muted", t("Up to 1,024 files · 32 MiB", "最多 1,024 个文件 · 32 MiB")),
    clear,
  );
  wrap.append(head, dir, picker, drop, details);
  controls.set(field, drop);
  function paint() {
    drop.setAttribute("aria-busy", String(folderPending));
    drop.dataset.ready = String(!folderPending && selection.length > 0);
    title.textContent = folderPending
      ? t("Reading folder…", "正在读取文件夹…")
      : folderTitle || t("Choose or drop a folder", "选择或拖入文件夹");
    hint.textContent = selection.length
      ? folderSize()
      : field.projectFolder
        ? t("Include the subfolder", "需包含子文件夹") + " " + field.projectFolder + "/"
        : t("Nested folders are preserved", "保留子目录结构");
    drop.setAttribute("aria-label", t("Choose folder", "选择文件夹") + " · " + title.textContent);
    clear.hidden = !selection.length && !folderPending;
  }
  async function replace(source, caption, clearing = false) {
    const revision = ++folderRevision;
    folderPending = true;
    selection = [];
    folderTitle = "";
    paint();
    dirty();
    const incoming = [],
      seen = new Set();
    let size = 0,
      visits = 0;
    function add(path, blob) {
      if (
        !path ||
        path.split("/").some((s) => !s || s === "." || s === "..") ||
        /[\\:\x00-\x1f]/.test(path)
      )
        throw Error(t("Invalid file path.", "文件路径无效。"));
      if (seen.has(path))
        throw Error(
          t("Duplicate path. Choose the parent folder.", "文件重名，请选择共同的上级目录。"),
        );
      size += blob.size;
      if (size > 32 * 1024 * 1024 || incoming.length >= 1024)
        throw Error(
          t(
            "Choose up to 1,024 files totaling at most 32 MiB.",
            "请选择最多 1,024 个文件，总大小不超过 32 MiB。",
          ),
        );
      seen.add(path);
      incoming.push({ path, blob });
    }
    async function visit(entry, prefix) {
      if (revision !== folderRevision || !wrap.isConnected) return;
      if (++visits > 8192 || prefix.split("/").length > 32)
        throw Error(t("Folder tree is too large.", "目录层次过深或文件夹过多。"));
      if (entry.isFile) {
        const file = await new Promise((ok, fail) => entry.file(ok, fail));
        add(prefix + entry.name, file);
      } else {
        const reader = entry.createReader();
        const nested =
          prefix + (source.length === 1 && entry === source[0] ? "" : entry.name + "/");
        while (revision === folderRevision && wrap.isConnected) {
          const batch = await new Promise((ok, fail) => reader.readEntries(ok, fail));
          if (!batch.length) break;
          for (const child of batch) await visit(child, nested);
        }
      }
    }
    let problem = "";
    try {
      for (const file of source) {
        if (file.isDirectory || file.isFile) await visit(file, "");
        else add(file.webkitRelativePath?.split("/").slice(1).join("/") || file.name, file);
      }
      if (!clearing && !incoming.length)
        throw Error(t("This folder has no files.", "该文件夹没有文件。"));
      if (revision !== folderRevision || !wrap.isConnected) return;
      selection = incoming.sort((a, b) => (a.path < b.path ? -1 : a.path > b.path ? 1 : 0));
      folderTitle = caption;
    } catch (e) {
      problem = e.message || t("Unable to read this selection.", "无法读取所选文件。");
    }
    if (revision !== folderRevision || !wrap.isConnected) return;
    folderPending = false;
    paint();
    dirty();
    if (problem) notify(problem);
  }
  const fileCaption = t("Selected files", "已选文件");
  for (const input of [picker, dir]) {
    input.onchange = () => {
      const items = [...input.files];
      if (items.length) replace(items, items[0].webkitRelativePath?.split("/")[0] || fileCaption);
      input.value = "";
    };
  }
  drop.ondragover = (e) => {
    e.preventDefault();
    drop.classList.add("over");
  };
  drop.ondragleave = () => drop.classList.remove("over");
  drop.ondrop = (e) => {
    e.preventDefault();
    drop.classList.remove("over");
    const entries = [...e.dataTransfer.items].map((i) => i.webkitGetAsEntry?.());
    if (entries.length && entries.every(Boolean)) {
      replace(
        entries,
        entries.length === 1 && entries[0].isDirectory ? entries[0].name : fileCaption,
      );
    } else replace([...e.dataTransfer.files], fileCaption);
  };
  if (folderPending) {
    folderRevision++;
    folderPending = false;
  }
  paint();
}
function folderPreview() {
  $("status").hidden = !selection.length;
  if (!selection.length) {
    center(
      "folder",
      t("No files selected", "尚未选择文件"),
      t(
        "Choose a folder or a group of files to begin.",
        "可以选择文件夹，也可以一次选择多个文件。",
      ),
    );
    return;
  }
  $("previewTitle").textContent = t("Selected files", "已选文件");
  // Editing a query should not rebuild hundreds of unchanged file rows.
  if ($("canvas").firstElementChild?.dataset.revision === String(folderRevision)) return;
  const list = el("div", "workspace-list");
  list.dataset.revision = String(folderRevision);
  for (const item of selection.slice(0, 200)) {
    const row = el("div", "file-row");
    row.append(
      icon("file", 17),
      el("span", null, item.path),
      el("small", "muted", byteSize(item.blob.size)),
    );
    list.append(row);
  }
  if (selection.length > 200)
    list.append(el("p", "muted", t("Showing the first 200 files.", "仅显示前 200 个文件。")));
  $("canvas").replaceChildren(list);
  metadata(folderTitle, folderSize(), "folder");
}
function showWorkspaceStatus(result) {
  if (result.rc === 1 && spec.entry.noMatch && !result.files.length && !result.logs) {
    $("status").hidden = true;
    center(
      "search",
      t("No matches", "没有匹配项"),
      t("Try different text or change the filters.", "试试其他关键词或修改筛选条件。"),
    );
    return true;
  }
  if (result.removed)
    notify(
      result.removed +
        t(
          " files removed only in memory. Originals are intact.",
          " 个文件仅从内存副本移除，原文件未被改动。",
        ),
    );
  if (!result.files.length && !result.rc) {
    $("status").hidden = true;
    center(
      "check",
      t("No new or changed files", "没有新增或改动的文件"),
      t("The tool finished without creating a result.", "处理已完成，本次没有生成可下载的结果。"),
    );
    return true;
  }
  if (result.files.length > 1)
    $("previewTitle").textContent = result.files.length + t(" results", " 个结果");
  return false;
}

// Display common filename:line:text reports with text nodes only. The
// download and raw view always use the actual stdout, including path prefixes.
function resultPreview(text, mode) {
  const root = el("div", "workspace-list results");
  const lines = text.split("\n").filter(Boolean);
  if (!lines.length) return null;
  // Never evaluate a user's regex in the UI. Limit the number of text and
  // mark nodes even for minified input full of one-character matches.
  const literal = spec.fields.find((f) => f.longFlag === "--fixed-strings");
  const needle =
    literal && !controls.get(literal)?.checked
      ? controls.get(spec.fields.find((f) => f.query))?.value
      : "";
  let marks = 500,
    group = null,
    mostRecent = null;
  for (const line of lines.slice(0, 150)) {
    const parts =
      mode === "lines"
        ? line.match(/^([^:]+):(\d+):(.*)$/)
        : mode === "counts"
          ? line.match(/^([^:]+):(\d+)$/)
          : [line, line];
    if (!parts) return null;
    const [, path, num, content] = parts;
    const label = path.replace(/^\.\//, "");
    if (mode !== "lines") {
      const row = el("div", "file-row");
      row.append(icon("file", 17), el("span", null, label));
      if (num) row.append(el("b", "match-count", num));
      root.append(row);
      continue;
    }
    if (mostRecent !== path) {
      mostRecent = path;
      group = el("section", "match-group");
      const head = el("div", "match-path");
      head.append(icon("file", 16), el("strong", null, label));
      group.append(head);
      root.append(group);
    }
    const row = el("div", "match-line"),
      code = el("code");
    let start = 0;
    while (needle && marks > 0) {
      const at = content.indexOf(needle, start);
      if (at < 0) break;
      code.append(content.slice(start, at), el("mark", null, needle));
      marks--;
      start = at + needle.length;
    }
    code.append(content.slice(start));
    row.append(el("span", "muted", num), code);
    group.append(row);
  }
  if (lines.length > 150)
    root.append(
      el(
        "p",
        "muted",
        t("First 150 lines. Download for all results.", "预览前 150 行，下载可查看全部。"),
      ),
    );
  return root;
}
