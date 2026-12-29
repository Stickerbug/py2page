// Only bundled for the GitHub Git Data transport.
let listing, observedHead;
const githubErrors = {
  badProject: t("Enter owner/repository.", "请填写所有者/仓库名。"),
  invalidResponse: t("The API returned an unexpected response.", "接口返回的数据格式不符合预期。"),
  invalidBlob: t(
    "A file differs from its Git object ID. No changes applied.",
    "文件与 Git 对象 ID 不符，未应用更改。",
  ),
  changedBase: t(
    "This branch changed. Save to a new branch or export your ZIP before reopening.",
    "远端已更新。请改用新分支，或导出 ZIP 后重新打开仓库。",
  ),
  unexpectedTree: t(
    "The proposed tree contains unexpected changes. Branch left untouched.",
    "文件树包含预期之外的改动，未更新分支。",
  ),
  pendingChanges: t("Publish your commits before refreshing files.", "请先同步本地提交。"),
  selectionLimit: t(
    "Select 1–32 files, up to 4 MiB each and 8 MiB total.",
    "请选择 1 至 32 个文件，单个不超过 4 MiB，合计不超过 8 MiB。",
  ),
  foreignBackup: t(
    "Open a ZIP exported from a GitHub workspace for this API site.",
    "请使用从同一 API 站点的 GitHub 工作区导出的 ZIP。",
  ),
  unsupportedFile: t(
    "Some files cannot be refreshed. Reopen the repository to select files.",
    "部分文件无法更新，请重新打开仓库选择文件。",
  ),
  truncatedTree: t(
    "The tree is incomplete or exceeds 20,000 entries. Choose a smaller project.",
    "目录树不完整或超过 20,000 项，请选择更小的项目。",
  ),
  responseLimit: t("An API response exceeded 8 MiB.", "单次响应超过 8 MiB。"),
  rateLimit: t(
    "API rate limit reached. Wait or supply a token.",
    "已达接口调用频率限制，请稍后重试或使用令牌。",
  ),
  reloadTree: t("Load the file list again.", "请重新读取文件列表。"),
  tokenRequired: t(
    "Enter a token with Contents write access.",
    "请输入具有 Contents 写权限的令牌。",
  ),
  branchExists: t("Choose a different name for the new branch.", "请为新分支填写其他名称。"),
  rejectedRef: t(
    "GitHub rejected the branch update. Check for newer commits, branch rules or a duplicate branch name.",
    "分支更新被拒绝。请检查新提交、分支保护规则或同名分支。",
  ),
  unknownRef: t(
    "The final update could not be confirmed. Check the remote branch before retrying.",
    "无法确认最后一次更新，请检查远端分支后再重试。",
  ),
  "HTTP 401": t("HTTP 401 · Check your access token.", "HTTP 401 · 请检查访问令牌。"),
  "HTTP 403": t(
    "HTTP 403 · Check repository access, rate limits and branch rules.",
    "HTTP 403 · 请检查仓库权限、访问频率及分支保护规则。",
  ),
  "HTTP 404": t(
    "HTTP 404 · Check repository, branch and read permission.",
    "HTTP 404 · 请检查仓库、分支和读取权限。",
  ),
  "Invalid branch name": t("Use a simple Git branch name.", "请使用简单有效的 Git 分支名。"),
};
function githubProblem(msg) {
  if (msg.startsWith("pathConflict: "))
    return (
      t("An unselected path would be overwritten. Rename ", "存在同名的未选文件或目录，请重命名 ") +
      msg.slice(14)
    );
  if (/failed to fetch|networkerror/i.test(msg))
    return t(
      "Cannot reach the API. Check your connection and site access.",
      "无法连接 API，请检查网络与站点访问权限。",
    );
  return githubErrors[msg];
}
function githubDone(op, data) {
  if (op === "gh-open" || op === "init" || op === "restore") listing = null;
  if (["init", "restore", "gh-open", "gh-pull", "gh-publish"].includes(op)) observedHead = null;
  if (op === "gh-check") observedHead = data.note;
  return {
    "gh-check":
      observedHead === snapshot.github?.base
        ? t("Up to date", "远端没有新提交")
        : t("Branch has changed", "远端已有更新"),
    "gh-open": t("Files ready for local editing", "文件已就绪，可离线编辑"),
    "gh-pull": t("Files refreshed", "已更新本地文件"),
    "gh-publish": t("Published one commit", "已写入一次 GitHub 提交"),
  }[op];
}
function tokenInput() {
  const token = input("remote-token", "", "password");
  token.autocomplete = "new-password";
  token.placeholder = t("Optional for public reads", "公开读取可留空");
  return token;
}
function takeToken(token) {
  const value = token.value.trim();
  token.value = "";
  return value;
}
function credentialField(token) {
  const group = el("details", "gh-access");
  group.append(
    el("summary", null, t("Access token", "访问令牌")),
    token,
    tip(
      t("Cleared when each action starts. Send only to ", "每次操作开始时清空，仅发送到 ") +
        spec.origin,
    ),
  );
  return group;
}
function githubPicker(area) {
  const repo = input("remote-repo", listing?.repo || spec.preset.repo || "");
  repo.placeholder = t("owner/repository or GitHub URL", "owner/repository 或 GitHub 链接");
  const branch = input("remote-branch", listing?.branch || spec.preset.remoteBranch || "");
  branch.placeholder = t("Default branch", "默认分支");
  const token = tokenInput();
  const load = () => {
    if (!repo.value.trim()) return repo.focus();
    repo.value = repo.value
      .trim()
      .replace(/^https:\/\/github\.com\//i, "")
      .replace(/\/$/, "")
      .replace(/\.git$/, "");
    execute("gh-list", {
      repo: repo.value.trim(),
      branch: branch.value.trim(),
      token: takeToken(token),
    });
  };
  const form = el("form", "panel-content");
  form.onsubmit = (event) => {
    event.preventDefault();
    load();
  };
  const list = act(
    "gh-list",
    t("Load file list", "读取文件列表"),
    null,
    "tool-btn solid client-run",
    "folder",
  );
  list.type = "submit";
  form.append(
    labeled(t("Repository", "仓库"), repo),
    labeled(t("Branch", "分支"), branch),
    credentialField(token),
    list,
  );
  if (listing?.privateRead) form.querySelector("details").open = true;
  const left = dataPanel(headRow(t("Open repository", "打开仓库")), form);
  const right = dataPanel();
  const prompt = () => {
    const sample = act(
      "gh-sample",
      "octocat/Spoon-Knife",
      () => {
        repo.value = "octocat/Spoon-Knife";
        branch.value = "";
        token.value = "";
        load();
      },
      "tool-btn mini",
      "repo",
    );
    right.replaceChildren(
      box(
        "gh-intro",
        box("gh-illustration", icon("folder", 32)),
        el("h2", null, t("Choose files to edit", "选择要编辑的文件")),
        tip(
          t(
            "Load the file list, then download just the files you need. Edit offline and publish them in one commit.",
            "读取目录后，只下载你需要的文件。可以离线编辑，再合并为一次提交。",
          ),
        ),
        box("client-tools", tip(t("Try a public repo", "试用公开仓库")), sample),
      ),
    );
  };
  repo.oninput = branch.oninput = () => {
    listing = null;
    prompt();
  };
  if (listing) githubList(right, token);
  else prompt();
  area.append(box("client-panes", left, right));
}
function githubList(panel, token) {
  const { files, skipped, base, branch } = listing;
  const picked = new Set();
  const { maxPaths, totalBytes } = spec.github;
  const small = files.length <= maxPaths && files.reduce((sum, f) => sum + f.size, 0) <= totalBytes;
  const search = input("gh-filter", "", "search");
  search.placeholder = t("Filter by path", "按路径筛选");
  search.setAttribute("aria-label", search.placeholder);
  const list = box("client-list gh-list");
  const detail = tip("");
  const head = el("code", "chip", branch + " · " + base.slice(0, 8));
  const open = act(
    "gh-open",
    t("Open selected files", "打开所选文件"),
    () => {
      execute("gh-open", { base, paths: [...picked], token: takeToken(token) }, "files");
    },
    "tool-btn solid",
    "download",
  );
  const toggle = act(
    "gh-select",
    "",
    () => {
      if (picked.size) picked.clear();
      else for (const f of filtered()) picked.add(f.path);
      drawList();
    },
    "quiet",
  );
  const filtered = () =>
    files.filter((f) => f.path.toLowerCase().includes(search.value.toLowerCase()));
  const refresh = () => {
    const size = files.reduce((sum, f) => sum + (picked.has(f.path) ? f.size : 0), 0);
    const tooBig = picked.size > maxPaths || size > totalBytes;
    open.disabled = tooBig || picked.size === 0;
    detail.textContent =
      picked.size +
      " / " +
      maxPaths +
      t(" files", " 个文件") +
      " · " +
      sizeText(size) +
      " / " +
      sizeText(totalBytes);
    detail.classList.toggle("gh-error", tooBig);
    toggle.textContent = picked.size ? t("Clear selection", "清空选择") : t("Select all", "全选");
    toggle.disabled = !picked.size && filtered().length > maxPaths;
  };
  function drawList() {
    const shown = filtered();
    let count = 0;
    list.replaceChildren();
    function more() {
      const fragment = document.createDocumentFragment();
      for (const f of shown.slice(count, count + 100)) {
        const check = input("", "", "checkbox");
        check.removeAttribute("id");
        check.setAttribute("aria-label", f.path);
        check.checked = picked.has(f.path);
        check.onchange = () => {
          if (check.checked) picked.add(f.path);
          else picked.delete(f.path);
          refresh();
        };
        const item = el("label", "file-item");
        item.append(
          check,
          icon("file", 16),
          el("span", null, f.path),
          el("small", null, sizeText(f.size)),
        );
        fragment.append(item);
      }
      count += 100;
      if (count < shown.length) {
        const next = act(
          "gh-more",
          t("Show more", "查看更多"),
          () => {
            next.remove();
            more();
          },
          "quiet",
        );
        fragment.append(next);
      }
      list.append(fragment);
    }
    more();
    if (!shown.length) list.append(empty(t("No matching files", "没有匹配的文件")));
    refresh();
  }
  if (small) for (const f of files) picked.add(f.path);
  search.oninput = drawList;
  panel.append(headRow(t("Files", "文件") + " · " + files.length, head, box("push", toggle)));
  if (files.length > 8) panel.append(box("gh-search", search));
  panel.append(list);
  const bottom = box("panel-foot", box("client-tools", detail, box("push", open)));
  if (skipped)
    bottom.append(
      tip(
        skipped +
          t(
            " paths skipped (size, unsupported path or file type).",
            " 项因大小、路径或文件类型限制已跳过。",
          ),
      ),
    );
  if (token.closest("details").open)
    bottom.append(
      tip(t("For a private repo, enter your token again.", "私有仓库请再次输入令牌。")),
    );
  panel.append(bottom);
  drawList();
}

async function reviewChange(path) {
  if (active) return;
  try {
    const data = await call("read", { path, forPublish: true });
    const preview = data.binary
      ? empty(t("Binary or large file", "二进制文件或较大的文件") + " · " + sizeText(data.size))
      : lines(data.original, data.text);
    modal(
      path,
      tip(
        t(
          "Saved snapshot → local commit. Uncommitted edits are excluded.",
          "上次同步 → 本地提交，不含尚未提交的编辑。",
        ),
      ),
      box("gh-diff", preview),
    );
  } catch (e) {
    problem(e);
  }
}
function githubSync(area) {
  const link = snapshot.github;
  if (!link) return githubPicker(area);
  const token = tokenInput();
  const modified = dirty(snapshot).length;
  const pending = link.changes;
  const moved = observedHead && observedHead !== link.base;
  const read = act(
    "gh-check",
    t("Check branch", "检查分支"),
    () => execute("gh-check", { token: takeToken(token) }),
    "tool-btn",
    "sync",
  );
  const pull = act(
    "gh-pull",
    t("Refresh files", "更新文件"),
    () => execute("gh-pull", { token: takeToken(token) }),
    "tool-btn",
    "download",
  );
  pull.disabled = !!modified || !!pending.length;
  const body = box(
    "panel-content",
    box("client-tools", icon("repo"), el("strong", "gh-target", link.repo)),
    box(
      "client-tools",
      el("span", "chip", link.branch),
      el("code", "client-path", link.base.slice(0, 10)),
    ),
    tip(
      link.all
        ? t("Tracking the full file list.", "跟踪整个文件列表。")
        : t("Only the selected paths are tracked.", "仅跟踪所选路径。"),
    ),
    labeled(t("Access token", "访问令牌"), token),
    tip(t("Cleared after each action. Only sent to ", "每次操作后清空，仅发送到 ") + spec.origin),
    box("client-tools", read, pull),
  );
  if (pull.disabled)
    body.append(
      tip(
        t("Commit and publish changes before refreshing.", "请先提交并同步本地修改，再更新文件。"),
      ),
    );
  const left = dataPanel(headRow(t("GitHub branch", "GitHub 分支")), body);
  const right = dataPanel(headRow(t("Ready to publish", "待同步的文件") + " · " + pending.length));
  const changes = box("client-list gh-changes");
  for (const { path, kind } of pending) {
    const item = act("", "", () => reviewChange(path), "file-item", "file");
    item.title = t("Review changes", "查看差异");
    item.append(el("span", null, path), el("code", "gh-" + kind, kind), icon("right", 15));
    changes.append(item);
  }
  if (!pending.length) {
    const hint = modified
      ? t("Commit your changes to prepare them for GitHub.", "请先在本地提交更改。")
      : t("All local commits are synced.", "没有待同步的本地提交。");
    changes.append(
      box(
        "gh-intro",
        icon(modified ? "edit" : "check", 26),
        el("h2", null, hint),
        act(
          "gh-edit",
          t("Go to files", "查看文件"),
          () => {
            view = "files";
            feedback();
            draw();
          },
          "tool-btn mini",
          "file",
        ),
      ),
    );
  }
  right.append(changes);
  if (pending.length) {
    const msg = input("gh-message", snapshot.log[0]?.message.split("\n")[0] || "");
    const target = selectInput(
      "gh-target",
      [
        ["current", t("Update ", "更新 ") + link.branch],
        ["new", t("Create a new branch", "创建新分支")],
      ],
      moved ? "new" : "current",
    );
    const branch = input("gh-new-branch", spec.preset.newBranch || "");
    branch.placeholder = "feature/notes";
    const newField = labeled(t("New branch name", "新分支名称"), branch);
    target.onchange = () => {
      newField.hidden = target.value !== "new";
    };
    target.onchange();
    const publish = act(
      "gh-publish",
      t("Review commit", "核对提交"),
      () => {
        const newBranch = target.value === "new" ? branch.value.trim() : "";
        if (target.value === "new" && !newBranch) return branch.focus();
        if (!msg.value.trim()) return msg.focus();
        if (!token.value.trim()) {
          feedback(githubErrors.tokenRequired, true);
          return token.focus();
        }
        feedback();
        ask(
          t("Publish one GitHub commit?", "确认写入一次 GitHub 提交？"),
          spec.origin +
            "\n" +
            link.repo +
            " → " +
            (newBranch || link.branch) +
            (newBranch ? t(" (new branch)", "（新分支）") : "") +
            "\n" +
            t("Based on ", "基于 ") +
            link.base.slice(0, 12) +
            "\n\n" +
            msg.value.trim() +
            "\n\n" +
            pending.map((c) => c.kind + "  " + c.path).join("\n") +
            "\n\n" +
            t(
              "The token owner will create this commit. Uncommitted changes stay local.",
              "此提交将以令牌所属账号创建。未提交的更改保留在本地。",
            ),
          t("Publish commit", "确认提交"),
          () =>
            execute("gh-publish", {
              token: takeToken(token),
              newBranch,
              message: msg.value.trim(),
            }),
        );
      },
      "tool-btn solid client-run",
      "upload",
    );
    const foot = box("panel-foot");
    if (moved)
      foot.append(
        tip(
          t(
            "The remote moved. Choose a new branch to keep both versions.",
            "远端有新提交。可创建新分支保留两个版本。",
          ),
        ),
      );
    if (modified)
      foot.append(tip(t("Working changes will not be included.", "尚未提交的本地修改不会上传。")));
    foot.append(
      labeled(t("Commit message", "提交信息"), msg),
      labeled(t("Destination", "目标分支"), target),
      newField,
      publish,
    );
    right.append(foot);
  }
  area.append(box("client-panes", left, right));
}
