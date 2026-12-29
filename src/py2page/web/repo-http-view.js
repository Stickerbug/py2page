function remoteView(area) {
  const repo = input(
    "remote-repo",
    snapshot.url ? snapshot.url.slice(spec.origin.length + 1).replace(/\.git$/, "") : cachedRepo,
  );
  repo.placeholder = "owner/repository";
  repo.readOnly = !!snapshot.url;
  const branch = input("remote-branch", spec.preset.remoteBranch || snapshot.branch);
  const token = input("remote-token", "", "password");
  token.autocomplete = "new-password";
  const buttons = box("client-grid");
  const invoke = async (op, params) => {
    try {
      if (extension) {
        const u = new URL(spec.origin);
        const origins = [u.protocol + "//" + u.hostname + "/*"];
        if (!(await chrome.permissions.request({ origins })))
          throw Error(t("Site permission declined.", "未获网站访问权限。"));
      }
      cachedRepo = params.repo;
      params.token = token.value.trim();
      token.value = "";
      await execute(op, params, op === "clone" ? "files" : "remote");
    } catch (e) {
      problem(e);
    }
  };
  for (const [op, label] of [
    ["clone", t("Clone", "克隆")],
    ["fetch", t("Fetch", "获取")],
    ["pull", t("Pull", "拉取")],
    ["push", t("Push", "推送")],
  ]) {
    const btn = act(
      "git-" + op,
      label,
      () => {
        const params = { repo: repo.value.trim(), branch: branch.value.trim() };
        if (!/^[\w.-]+\/[\w.-]+$/.test(params.repo))
          return feedback(t("Enter owner/repository.", "请填写所有者/仓库名。"), true);
        const run = () => invoke(op, params);
        if (op === "push")
          ask(
            t("Push these commits?", "推送本地提交？"),
            snapshot.head.slice(0, 12) +
              "  →  " +
              spec.origin +
              "/" +
              params.repo +
              "\n" +
              params.branch +
              t(
                "\nLocal history and committed files will be sent to this repository.",
                "\n已提交的文件和相关历史将发送到上述仓库。",
              ),
            label,
            run,
          );
        else if (op === "clone") replaceWorkspace(run);
        else run();
      },
      "tool-btn" + (op === "push" ? " solid" : ""),
      op === "push" ? "upload" : op === "fetch" ? "sync" : "download",
    );
    btn.disabled = op === "push" && !snapshot.head;
    buttons.append(btn);
  }
  const left = dataPanel(
    headRow(t("Remote · origin", "远端 · origin")),
    box(
      "panel-content",
      tip(spec.origin),
      labeled(t("Repository", "仓库"), repo),
      labeled(t("Branch", "分支"), branch),
      labeled(t("Access token · optional", "访问令牌 · 可选"), token),
      buttons,
    ),
  );
  const right = dataPanel(headRow(t("Remote branches", "远端分支")));
  for (const { name, oid } of snapshot.remoteRefs)
    right.append(
      box(
        "commit-row",
        icon("branch"),
        box("", el("strong", null, name)),
        el("code", null, oid.slice(0, 8)),
      ),
    );
  if (!snapshot.remoteRefs.length)
    right.append(empty(t("Fetch to see the remote branch here.", "获取后可在这里查看远端分支。")));
  right.append(
    box(
      "panel-foot",
      tip(
        t(
          "Fetch leaves your working files intact. Pull only fast-forwards a clean branch. Push never forces an update.",
          "获取不会改动工作文件。拉取只允许干净分支快进。推送不会强制覆盖远端。",
        ),
      ),
      tip(
        extension
          ? t(
              "Chrome will ask for permission to contact this site.",
              "首次连接时浏览器会询问是否允许访问此站点。",
            )
          : t(
              "This page needs a server that permits browser Git requests. For GitHub, use the optional extension.",
              "本页需要服务端允许浏览器跨域访问 Git。连接 GitHub 可使用配套扩展。",
            ),
      ),
      tip(t("Credentials are cleared after each request.", "每次传输后清空令牌。")),
    ),
  );
  if (extension) {
    const revoke = act(
      "revoke",
      t("Remove site permission", "撤销站点权限"),
      async () => {
        const u = new URL(spec.origin);
        await chrome.permissions.remove({ origins: [u.protocol + "//" + u.hostname + "/*"] });
        token.value = "";
        feedback(t("Site permission removed.", "已撤销站点权限。"));
      },
      "quiet",
    );
    right.lastChild.append(revoke);
  }
  area.append(box("client-panes", left, right));
}
