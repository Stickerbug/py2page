const extension = payload.extension;
const isGitHub = !!spec.github;
const syncAllowed = !!spec.origin;
const views = [
  ["files", t("Changes", "更改"), "edit"],
  ["history", t("History", "历史"), "history"],
  ["branches", t("Branches", "分支"), "branch"],
];
if (isGitHub) views.pop();
if (syncAllowed) views.push(["remote", t("Sync", "同步"), "sync"]);
let view = syncAllowed ? "remote" : "files",
  snapshot,
  selected,
  worker,
  active,
  changed = false;
let authorName = "",
  authorEmail = "",
  cachedRepo = spec.preset.repo || "";
const errors = {
  dirty: t("Commit your changes first.", "请先提交工作区的更改。"),
  renameConflict: t("Choose an unused file path.", "请选择未被占用的文件路径。"),
  ignoredPath: t("The destination is ignored by Git.", "目标路径已被 Git 忽略。"),
  message: t("Enter a commit message.", "请填写提交信息。"),
  nothing: t("Stage at least one change.", "请先暂存需要提交的更改。"),
  conflict: t(
    "Merge conflict. The current branch is unchanged. Edit the overlapping lines before retrying.",
    "合并出现冲突，当前分支未变。请先处理双方修改的相同行。",
  ),
  cancelled: t(
    "Request stopped. Fetch again to check the remote state.",
    "请求已停止，请重新获取以确认远端状态。",
  ),
  branchMismatch: t("Push or pull the checked-out branch.", "推送或拉取时请选择当前分支。"),
  remoteMismatch: t(
    "This workspace is tied to another repository. Start a new workspace to change remotes.",
    "此工作区已关联其他仓库。更换远端请新建工作区。",
  ),
};
const dataPanel = (...items) => box("client-panel", ...items);
const headRow = (name, ...items) => box("panel-head", el("h2", null, name), ...items);
const empty = (text) => el("p", "empty-note", text);
const chosen = (data) => data.files.filter((f) => f.staged);
const dirty = (data) => data.files.filter((f) => f.modified || f.staged);
function call(op, params = {}) {
  if (active)
    return Promise.reject(Error(t("Another operation is running.", "请等待当前操作完成。")));
  return new Promise((resolve, reject) => {
    active = { resolve, reject };
    worker.postMessage({ ...params, op });
  });
}
function problem(reason) {
  const msg = reason.message;
  const specific = isGitHub && githubProblem(msg);
  if (specific) return feedback(specific, true);
  const network = /failed to fetch|networkerror/i.test(msg);
  feedback(
    network
      ? t(
          "Connection blocked or unreachable. Verify the Git server and CORS, or use the optional extension.",
          "连接被阻止或无法访问。请检查 Git 服务和跨域设置，或使用可选扩展。",
        )
      : errors[msg] || msg,
    true,
  );
}
async function execute(op, params = {}, next = view) {
  if (active) return;
  main.inert = true;
  feedback(t("Working…", "处理中…"));
  const online = op.startsWith("gh-") || ["push", "fetch", "pull", "clone"].includes(op);
  let cancel;
  if (online) {
    cancel = act(
      "stop-request",
      t("Cancel transfer", "取消传输"),
      () => worker.postMessage({ op: "cancel" }),
      "tool-btn",
    );
    main.after(cancel);
  }
  try {
    const data = await call(op, params);
    if (op === "backup") {
      download("repository.zip", data.zip);
      changed = false;
      feedback(
        t(
          "ZIP ready. It includes the working files and .git history.",
          "已导出包含工作文件和 .git 历史的 ZIP。",
        ),
      );
      return;
    }
    if (data.listing) {
      listing = data.listing;
      listing.privateRead = !!params.token;
      await draw();
      feedback();
      return;
    }
    snapshot = data.summary;
    const statusText = isGitHub && githubDone(op, data);
    if (["init", "demo", "restore", "clone", "gh-open"].includes(op)) selected = null;
    if (op === "init" || op === "restore") cachedRepo = spec.preset.repo || "";
    if (op === "edit") selected = params.path;
    if (op === "rename") selected = params.destination;
    if (op === "upload") selected = params.files[0]?.path;
    if (op !== "gh-check") changed = !["demo", "init", "restore", "clone", "gh-open"].includes(op);
    view = next;
    await draw();
    const done = [
      "push",
      "pull",
      "clone",
      "fetch",
      "commit",
      "merge",
      "restore",
      "init",
      "branch",
      "checkout",
    ].includes(op);
    if (isGitHub && op === "init") return feedback();
    if (statusText) return feedback(statusText + " · " + data.note.slice(0, 10));
    feedback(
      done
        ? (op === "restore"
            ? t("Workspace restored", "工作区已恢复")
            : "git " + op + t(" completed", " 已完成")) +
            (data.note ? " · " + String(data.note).slice(0, 9) : "")
        : "",
    );
  } catch (error) {
    problem(error);
  } finally {
    main.inert = false;
    cancel?.remove();
  }
}
function chooseFile(multiple, handler, zip = false, folder = false) {
  const picker = el("input");
  picker.type = "file";
  picker.multiple = multiple;
  if (folder) picker.webkitdirectory = true;
  if (zip) picker.accept = ".zip";
  picker.onchange = async () => {
    let files = [...picker.files];
    if (folder) {
      files = files.filter(
        (f) =>
          !f.webkitRelativePath
            .split("/")
            .slice(1)
            .some((s) =>
              /^(?:\.git|\.ssh|node_modules|\.env(?:\..*)?|\.venv|.*\.(?:pem|p12|key))$/i.test(s),
            ),
      );
      if (!files.length) return feedback(t("No supported files.", "没有可导入的文件。"), true);
    }
    if (!files.length) return;
    try {
      if (
        files.length > 1000 ||
        files.reduce((n, f) => n + f.size, 0) > (zip ? 33 : 32) * 1024 * 1024
      )
        throw Error(t("Selection too large.", "所选文件过大。"));
      await handler(files);
    } catch (error) {
      problem(error);
    }
  };
  picker.click();
}
function replaceWorkspace(fn) {
  ask(
    t("Replace this workspace?", "替换当前工作区？"),
    t(
      "Export a ZIP first to keep your current files and history. This only replaces the in-memory copy.",
      "如需保留当前文件和历史，请先导出 ZIP。操作仅替换内存中的工作区。",
    ),
    t("Replace", "替换"),
    fn,
  );
}
function loadZip() {
  chooseFile(
    false,
    async ([file]) => {
      const zip = new Uint8Array(await file.arrayBuffer());
      replaceWorkspace(() => execute("restore", { zip }, "files"));
    },
    true,
  );
}
function upload() {
  chooseFile(true, async (list) => {
    const files = await Promise.all(
      list.map(async (f) => ({ path: f.name, bytes: new Uint8Array(await f.arrayBuffer()) })),
    );
    const run = () => execute("upload", { files });
    if (files.some((a) => snapshot.files.some((b) => a.path === b.path)))
      ask(
        t("Replace matching files?", "替换同名文件？"),
        list.map((f) => f.name).join("\n"),
        t("Replace", "替换"),
        run,
      );
    else run();
  });
}
function importFolder() {
  chooseFile(
    true,
    (list) => {
      const paths = list.map((f) => f.webkitRelativePath.split("/").slice(1).join("/"));
      ask(
        t("Import this working tree?", "导入此工作目录？"),
        t(
          "Matching files in memory will be replaced. Excludes .git, .ssh, .env*, .venv, node_modules and common key files.",
          "内存中同名文件将被替换。已排除 .git、.ssh、.env、.venv、node_modules 和常见密钥文件。",
        ) +
          "\n\n" +
          paths.length +
          t(" files", " 个文件") +
          "\n" +
          paths.slice(0, 12).join("\n") +
          (paths.length > 12 ? "\n…" : ""),
        t("Import", "导入"),
        async () => {
          try {
            const files = await Promise.all(
              list.map(async (f, i) => ({
                path: paths[i],
                bytes: new Uint8Array(await f.arrayBuffer()),
              })),
            );
            await execute("upload", { files });
          } catch (e) {
            problem(e);
          }
        },
      );
    },
    false,
    true,
  );
}
function edit(path = "", text = "", overwrite = false) {
  const file = input("edit-path", path);
  file.placeholder = "docs/notes.md";
  file.readOnly = overwrite;
  const contents = input("edit-content", text, "textarea");
  contents.style.fontFamily = "var(--mono)";
  const save = act(
    "save-file",
    t("Save changes", "保存更改"),
    () => {
      if (!file.value) return file.focus();
      dialog.close();
      const body =
        overwrite && text.includes("\r\n")
          ? contents.value.replaceAll("\n", "\r\n")
          : contents.value;
      execute("edit", { path: file.value, text: body, overwrite });
    },
    "tool-btn solid",
  );
  modal(
    overwrite ? t("Edit file", "编辑文件") : t("New file", "新建文件"),
    labeled(t("File path", "文件路径"), file),
    labeled(t("Contents", "文件内容"), contents),
    box("client-end", save),
  );
  (overwrite ? contents : file).focus();
}
function identityDialog(op, branch) {
  const name = input("author", authorName),
    email = input("email", authorEmail, "email");
  const submit =
    op === "commit" ? t("Commit locally", "提交到本地") : t("Merge branch", "合并分支");
  const msg = input("commit-message", spec.preset.message || "");
  msg.placeholder = t("Describe the change", "概括本次更改");
  const action = act(
    "submit-commit",
    submit,
    () => {
      if (op === "commit" && !msg.value.trim()) return msg.focus();
      if (!name.value.trim()) return name.focus();
      if (!email.value || !email.reportValidity()) return email.focus();
      authorName = name.value.trim();
      authorEmail = email.value.trim();
      dialog.close();
      execute(
        op,
        { message: msg.value, name: authorName, email: authorEmail, branch },
        op === "commit" ? "history" : "branches",
      );
    },
    "tool-btn solid",
  );
  const body =
    op === "commit"
      ? [
          el(
            "p",
            "client-summary",
            chosen(snapshot)
              .map((f) => f.path)
              .join("\n"),
          ),
          labeled(t("Commit message", "提交信息"), msg),
        ]
      : [el("p", "client-summary", branch + " → " + snapshot.branch)];
  modal(
    submit,
    ...body,
    labeled(t("Author", "作者"), name),
    labeled(t("Author email", "作者邮箱"), email),
    tip(t("These details will be part of the commit history.", "作者信息会写入提交历史。")),
    box("client-end", action),
  );
  (op === "commit" ? msg : name).focus();
}
function createBranch() {
  const name = input("branch-name", spec.preset.newBranch || "");
  name.placeholder = "feature/notes";
  const toggle = input("switch-after", "", "checkbox");
  toggle.checked = true;
  const label = el("label", "client-tools");
  label.append(toggle, t("Switch to this branch", "创建后切换到新分支"));
  modal(
    t("New branch", "新建分支"),
    labeled(t("Branch name", "分支名"), name),
    label,
    box(
      "client-end",
      act(
        "create-branch",
        t("Create", "创建"),
        () => {
          if (!name.value) return name.focus();
          dialog.close();
          execute("branch", { branch: name.value, switch: toggle.checked });
        },
        "tool-btn solid",
      ),
    ),
  );
  name.focus();
}
// A bounded line comparison for display. Git supplies both blobs and the index state.
function lines(old, text) {
  const split = (s) => (s === "" ? [] : s.match(/[^\n]*\n|[^\n]+$/g) || []);
  const a = split(old),
    b = split(text);
  if (a.length + b.length > 1200) return el("pre", "client-code", text);
  const table = Array.from({ length: a.length + 1 }, () => new Uint16Array(b.length + 1));
  for (let i = a.length - 1; i >= 0; i--)
    for (let j = b.length - 1; j >= 0; j--)
      table[i][j] =
        a[i] === b[j] ? 1 + table[i + 1][j + 1] : Math.max(table[i + 1][j], table[i][j + 1]);
  const wrap = box("client-diff");
  let i = 0,
    j = 0;
  while (i < a.length || j < b.length) {
    const same = a[i] === b[j],
      del = !same && (j === b.length || (i < a.length && table[i + 1][j] >= table[i][j + 1]));
    const line = del ? a[i] : b[j];
    const row = box(
      same ? "" : del ? "minus" : "plus",
      el("span", null, same || del ? ++i : ""),
      el("span", null, del ? "" : ++j),
      el("span", null, same ? "" : del ? "−" : "+"),
      el("code", null, line.replace(/\r?\n$/, "") || " "),
    );
    wrap.append(row);
  }
  return wrap;
}
function renameFile(path) {
  const destination = input("rename-path", path);
  const save = act(
    "save-rename",
    t("Move file", "移动文件"),
    () => {
      if (!destination.value || destination.value === path) return destination.focus();
      dialog.close();
      execute("rename", { path, destination: destination.value });
    },
    "tool-btn solid",
  );
  modal(
    t("Rename or move file", "重命名或移动文件"),
    labeled(t("New path", "新路径"), destination),
    tip(t("Stage both paths to commit the move.", "移动已跟踪的文件时，请同时暂存新旧路径。")),
    box("client-end", save),
  );
  destination.focus();
  destination.select();
}
let reading = 0;
async function showFile(file, panel) {
  const id = ++reading;
  selected = file.path;
  if (active) return;
  try {
    const data = await call("read", { path: selected });
    if (id !== reading || !panel.isConnected) return;
    const actions = box("client-tools push");
    const top = headRow(file.path, actions);
    if (!data.binary && file.exists)
      actions.append(
        act(
          "edit",
          t("Edit", "编辑"),
          () => edit(file.path, data.text, true),
          "tool-btn mini",
          "edit",
        ),
      );
    if (file.exists)
      actions.append(
        tooltip(
          act("rename", "", () => renameFile(file.path), "icon"),
          "swap",
          t("Rename or move", "重命名或移动"),
        ),
        tooltip(
          act(
            "delete",
            "",
            () =>
              ask(t("Delete this file?", "删除这个文件？"), file.path, t("Delete", "删除"), () =>
                execute("remove", { path: file.path }),
              ),
            "icon",
          ),
          "trash",
          t("Delete", "删除"),
        ),
      );
    const body = data.binary
      ? empty(t("Binary or large file", "二进制文件或较大的文件") + " · " + sizeText(data.size))
      : lines(data.original, data.text);
    const status = data.binary
      ? t("Preview unavailable", "无法预览")
      : t("HEAD ↔ Working tree", "HEAD ↔ 工作区");
    panel.replaceChildren(
      top,
      body,
      box(
        "panel-foot row",
        tip(status),
        el("code", "client-path", snapshot.head?.slice(0, 8) || ""),
      ),
    );
  } catch (error) {
    problem(error);
  }
}
async function fileView(area) {
  const list = box("client-list"),
    right = dataPanel(),
    all = dirty(snapshot);
  const add = act("stage-all", t("Stage all", "全部暂存"), () => execute("add"), "quiet");
  add.disabled = !all.some((f) => f.modified);
  const commit = act(
    "commit",
    t("Commit", "提交") + " · " + chosen(snapshot).length,
    () => identityDialog("commit"),
    "tool-btn solid client-run",
    "commit",
  );
  commit.disabled = !chosen(snapshot).length;
  const local = box(
    "client-tools",
    act("new-file", t("New file", "新建文件"), () => edit(), "tool-btn mini", "plus"),
    act("upload", t("Files", "导入文件"), upload, "tool-btn mini", "upload"),
    act("folder", t("Folder", "文件夹"), importFolder, "tool-btn mini", "folder"),
  );
  const left = dataPanel(
    headRow(t("Files", "文件") + " · " + snapshot.files.length, box("push", add)),
    list,
    box(
      "panel-foot",
      local,
      tip(
        t("Check a change to stage it for your next commit.", "勾选更改，将其暂存到下一次提交。"),
      ),
      commit,
    ),
  );
  area.append(box("client-panes", left, right));
  const ordered = [...snapshot.files].sort(
    (a, b) => Number(b.staged || b.modified) - Number(a.staged || a.modified),
  );
  const current = ordered.find((f) => f.path === selected) || ordered[0];
  for (const file of ordered) {
    const check = input("", "", "checkbox");
    check.removeAttribute("id");
    check.checked = file.staged;
    check.indeterminate = file.modified && file.staged;
    check.disabled = !file.modified && !file.staged;
    check.setAttribute("aria-label", file.path);
    check.onchange = () => execute(check.checked ? "add" : "unstage", { path: file.path });
    const row = box("file-item" + (file === current ? " active" : ""), check);
    const btn = act(
      "",
      "",
      () => {
        if (active) return;
        for (const item of list.children) item.classList.toggle("active", item === row);
        showFile(file, right);
      },
      "",
      "file",
    );
    btn.title = file.path;
    const kind = !file.exists
      ? "deleted"
      : !file.tracked
        ? "added"
        : file.modified || file.staged
          ? "edited"
          : "";
    btn.append(
      el("span", null, file.path),
      el("span", kind, { added: "A", edited: "M", deleted: "D" }[kind] || ""),
    );
    row.append(btn);
    list.append(row);
  }
  if (!current) {
    list.append(empty(t("Add your first file", "添加第一个文件")));
    right.append(
      empty(t("New files and edits will appear here.", "新文件和修改内容会显示在这里。")),
    );
  } else await showFile(current, right);
}

function historyView(area) {
  const history = dataPanel(
    headRow(
      isGitHub ? t("Local commits", "本地提交") : t("Recent commits", "最近提交"),
      el("span", "chip", snapshot.branch),
    ),
  );
  for (const item of snapshot.log) {
    const info = item.name + " · " + new Date(item.when * 1000).toLocaleString(spec.language);
    const hash = el("code", null, item.oid.slice(0, 8));
    hash.title = item.oid;
    history.append(
      box(
        "commit-row",
        icon(item.parents > 1 ? "branch" : "commit", 19),
        box("", el("strong", null, item.message), el("small", null, info)),
        hash,
      ),
    );
  }
  if (!snapshot.head)
    history.append(
      empty(t("Make your first commit to start the history.", "首次提交后就能看到历史记录。")),
    );
  area.append(history);
}
function branchView(area) {
  const add = act(
    "new-branch",
    t("New branch", "新建分支"),
    createBranch,
    "tool-btn mini solid",
    "plus",
  );
  add.disabled = !snapshot.head;
  const list = dataPanel(headRow(t("Local branches", "本地分支"), box("push", add)));
  for (const branch of snapshot.branches) {
    const row = box("commit-row", icon("branch"), box("", el("strong", null, branch)));
    if (branch === snapshot.branch) row.append(el("code", null, t("Current", "当前分支")));
    else
      row.append(
        act("", t("Switch", "切换"), () => execute("checkout", { branch }), "tool-btn mini"),
        act("", t("Merge", "合并"), () => identityDialog("merge", branch), "tool-btn mini"),
      );
    list.append(row);
  }
  if (!snapshot.head)
    list.append(empty(t("Commit before creating a branch.", "请先创建一次提交。")));
  area.append(list);
}
async function draw() {
  const picking = isGitHub && !snapshot.github;
  const branch = picking
    ? null
    : box(
        "chip",
        icon("branch", 15),
        snapshot.github ? snapshot.github.repo + " · " + snapshot.github.branch : snapshot.branch,
      );
  const tools = box(
    "client-tools push",
    act(
      "init",
      t("New", "新建"),
      () =>
        replaceWorkspace(() =>
          execute("init", { branch: spec.preset.branch }, isGitHub ? "remote" : "files"),
        ),
      "tool-btn",
      "plus",
    ),
    act("restore", t("Open ZIP", "打开 ZIP"), loadZip, "tool-btn", "folder"),
    act(
      "export",
      t("Export ZIP", "导出 ZIP"),
      () => execute("backup"),
      "tool-btn solid",
      "download",
    ),
  );
  if (picking) {
    tools.querySelector("#init").hidden = true;
    tools.querySelector("#export").hidden = true;
  }
  const nav = box("client-tabs");
  for (const [id, label, symbol] of views) {
    const btn = act(
      "tab-" + id,
      label +
        (id === "files"
          ? " · " + dirty(snapshot).length
          : id === "remote" && snapshot.github?.changes.length
            ? " · " + snapshot.github.changes.length
            : ""),
      () => {
        if (active) return;
        feedback();
        view = id;
        draw();
      },
      "",
      symbol,
    );
    btn.setAttribute("aria-pressed", String(view === id));
    nav.append(btn);
  }
  const area = box("client-area");
  const footer = box(
    "client-tools workspace-footer",
    tip(
      picking
        ? t(
            "Downloads a file snapshot, without remote history.",
            "仅获取文件快照，不下载远端提交历史。",
          )
        : sizeText(snapshot.bytes) +
            " · " +
            t("In memory only. Export a ZIP before closing.", "仅保存在内存中，关闭前请导出 ZIP。"),
    ),
    box("push", credits("isomorphic-git 1.45.16")),
  );
  if (picking) nav.hidden = true;
  if (isGitHub && view !== "remote" && snapshot.github?.changes.length) {
    const pending = act(
      "gh-ready",
      t("Publish to GitHub", "同步到 GitHub"),
      () => {
        feedback();
        view = "remote";
        draw();
      },
      "tool-btn solid mini",
      "upload",
    );
    nav.append(pending);
    pending.style.marginLeft = "auto";
  }
  main.replaceChildren(header(...(branch ? [branch] : []), tools), nav, message, area, footer);
  await {
    files: fileView,
    history: historyView,
    branches: branchView,
    remote: !syncAllowed ? null : isGitHub ? githubSync : remoteView,
  }[view](area);
}
async function start() {
  main.append(message);
  let url = "worker.js";
  if (!extension) {
    const bytes = Uint8Array.from(atob(payload.worker), (ch) => ch.charCodeAt(0));
    const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
    url = URL.createObjectURL(
      new Blob([await new Response(stream).arrayBuffer()], { type: "text/javascript" }),
    );
  }
  worker = new Worker(url);
  worker.onmessage = ({ data }) => {
    if (data.progress) {
      feedback(
        t("Transferring", "正在传输") + " · " + data.progress.done + " / " + data.progress.total,
      );
      return;
    }
    const job = active;
    active = null;
    if (data.error) job.reject(Error(data.error));
    else job.resolve(data);
  };
  worker.onerror = (e) => {
    const err = Error(e.message || "Git worker error");
    active?.reject(err);
    active = null;
    problem(err);
  };
  if (!extension) URL.revokeObjectURL(url);
  const previous = t(
    "# Walking notes\n\n## Saturday\n\n- Meet at the station at 09:00\n- Follow the coast path\n- Lunch at the lighthouse\n\n## Bring\n\n- Water\n- A map\n",
    "# 周末徒步计划\n\n## 星期六\n\n- 09:00 在车站集合\n- 沿海岸小径出发\n- 在灯塔下吃午餐\n\n## 随身物品\n\n- 水壶\n- 地图\n",
  );
  const updated = previous.replace("09:00", "08:30") + t("- Sunscreen\n", "- 防晒霜\n");
  await execute(spec.demo ? "demo" : "init", {
    branch: spec.preset.branch,
    initialMessage: t("Plan a coastal walk", "记录海岸步行路线"),
    initial: { "README.md": previous, "stops.csv": "name,km\nCliffs,2\nLighthouse,4\n" },
    changes: {
      "README.md": updated,
      "notes.txt": t("Look up the tide times.\n", "出发前查一下潮汐时间。\n"),
    },
  });
}
window.addEventListener("beforeunload", (e) => {
  if (changed) {
    e.preventDefault();
    e.returnValue = true;
  }
});
start().catch(problem);
