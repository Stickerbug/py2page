<!doctype html>
<html lang="en">
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <meta
    http-equiv="Content-Security-Policy"
    content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
  />
  <title>py2page · Compatibility</title>
  <style>
    :root {
      color-scheme: light dark;
      --bg: #f6f7f6;
      --paper: #fff;
      --ink: #172326;
      --dim: #57656a;
      --line: #dfe4e3;
      --direct: #097560;
      --adapted: #10718b;
      --configured: #2254a0;
      --command: #855711;
      --version: #874184;
      --engine: #6252b5;
      --failed: #bf393a;
      font:
        16px/1.5 system-ui,
        -apple-system,
        BlinkMacSystemFont,
        "Segoe UI",
        sans-serif;
      background: var(--bg);
      color: var(--ink);
    }
    @media (prefers-color-scheme: dark) {
      :root {
        --bg: #111619;
        --paper: #191f23;
        --ink: #f0f4f5;
        --dim: #abb9bf;
        --line: #363f45;
        --direct: #58d4b0;
        --adapted: #64cfea;
        --configured: #82b9ff;
        --command: #f1c470;
        --version: #e6a1e1;
        --engine: #b5abff;
        --failed: #ff8d90;
      }
    }
    * {
      box-sizing: border-box;
    }
    body {
      margin: 0 auto;
      max-width: 1120px;
      padding: 0 clamp(16px, 4vw, 48px) 64px;
    }
    header,
    nav,
    section,
    footer,
    .line,
    .tools {
      display: flex;
      align-items: center;
      gap: 12px;
    }
    header,
    footer,
    .line {
      justify-content: space-between;
    }
    header {
      padding: 22px 0;
      border-bottom: 1px solid var(--line);
      font-weight: 650;
      letter-spacing: -0.02em;
    }
    header span {
      display: flex;
      align-items: center;
      gap: 0.6rem;
    }
    svg {
      width: 23px;
      height: 23px;
      color: var(--direct);
    }
    button,
    select,
    input {
      color: inherit;
      font: inherit;
      font-size: 0.92rem;
      min-height: 42px;
      background: var(--paper);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 0.55rem 0.85rem;
    }
    button,
    summary,
    select {
      cursor: pointer;
    }
    button:hover,
    select:hover,
    input:hover {
      border-color: var(--dim);
    }
    :focus-visible {
      outline: 3px solid var(--configured);
      outline-offset: 3px;
    }
    #lang {
      font-size: 0.85rem;
      padding: 5px 11px;
      min-height: 34px;
    }
    h1 {
      font-size: clamp(1.85rem, 4.1vw, 2.85rem);
      letter-spacing: -0.045em;
      line-height: 1.17;
      margin: 36px 0 12px;
    }
    p {
      color: var(--dim);
      margin: 0;
      max-width: 80ch;
      text-wrap: pretty;
    }
    #groups {
      margin: 22px 0 0;
      gap: 12px 22px;
      flex-wrap: wrap;
      border-bottom: 1px solid var(--line);
    }
    #groups button {
      background: none;
      border: 0;
      border-bottom: 2px solid transparent;
      min-height: 34px;
      border-radius: 0;
      padding: 5px 0 9px;
      font-size: 0.91rem;
      color: var(--dim);
      font-weight: 560;
    }
    #groups button[aria-pressed="true"],
    #groups button:hover {
      border-color: var(--direct);
      color: var(--direct);
    }
    #summary {
      margin: 17px 0 14px;
      display: grid;
      grid-auto-flow: column;
      grid-auto-columns: minmax(0, 1fr);
      gap: 0;
    }
    #summary button {
      background: transparent;
      text-align: left;
      padding: 0 0 0 clamp(10px, 3vw, 32px);
      border: none;
      border-left: 1px solid var(--line);
      border-radius: 0;
      min-width: 0;
    }
    #summary button:first-child { border: none; padding-left: 0; }
    #summary b {
      font-size: clamp(1.05rem, 3.5vw, 1.58rem);
      letter-spacing: -0.04em;
      font-variant-numeric: tabular-nums;
      line-height: 1.25;
      display: block;
    }
    #summary span {
      color: var(--dim);
      font-size: .88rem;
      display: block;
      margin-top: 3px;
    }
    #summary button:is(:hover,[aria-pressed=true]) b { color: var(--direct) }
    #summary button[aria-pressed=true] span { color: var(--direct); text-decoration: underline; text-underline-offset: 3px; }
    #comparison:not(:empty) { display: block; margin: 0 0 10px; font-weight: 560; }
    #clear {
      background: none;
      min-height: 28px;
      font-size: .85rem;
      padding: 0;
      border: none;
      color: var(--direct);
    }
    #clear:hover { text-decoration: underline; }
    #meta { margin-left: auto; }
    .line { justify-content: start; flex-wrap: wrap; row-gap: 2px; min-height: 28px; margin-top: 15px; }
    .body .notice {
      margin: 12px 0;
      border-left: 3px solid var(--version);
      padding-left: 12px;
      font-size: .9rem;
    }
    #method {
      font-size: 0.93rem;
      max-width: 97ch;
    }
    #key button {
      padding: 3px 0;
      min-height: 28px;
      line-height: 1;
      border: 0;
      background: none;
      border-radius: 0;
    }
    #key button[aria-pressed="true"],
    #key button:hover {
      text-decoration: underline;
      text-underline-offset: 4px;
    }
    #chart {
      display: flex;
      gap: 2px;
      height: 11px;
      border-radius: 4px;
      overflow: hidden;
    }
    #key {
      margin: 14px 0 25px;
      flex-wrap: wrap;
      gap: 6px 20px;
    }
    #key button,
    .status {
      font-size: 0.85rem;
      font-weight: 580;
      display: flex;
      align-items: center;
      gap: 7px;
    }
    #key b {
      font-variant-numeric: tabular-nums;
    }
    #key button:before,
    .status:before {
      content: "";
      width: 8px;
      height: 8px;
      border-radius: 50%;
      background: var(--tone);
      flex-shrink: 0;
    }
    .status {
      color: var(--tone);
    }
    .tools {
      flex-wrap: wrap;
      gap: 9px;
      margin-top: 27px;
    }
    .tools input {
      flex: 1 1 195px;
      min-width: 0;
    }
    .tools select {
      max-width: 160px;
      min-width: 0;
    }
    small,
    .sub,
    footer,
    #meta,
    .line {
      color: var(--dim);
      font-size: 0.85rem;
    }
    .line {
      margin: 13px 0 8px;
      font-variant-numeric: tabular-nums;
    }
    #results {
      background: var(--paper);
      border: 1px solid var(--line);
      border-radius: 12px;
    }
    details + details {
      border-top: 1px solid var(--line);
    }
    summary {
      list-style: none;
      display: grid;
      grid-template-columns: minmax(150px, 1fr) minmax(235px, 2fr) minmax(124px, 0.7fr) 11px;
      align-items: center;
      gap: 10px 18px;
      padding: 14px 20px;
    }
    summary::-webkit-details-marker {
      display: none;
    }
    summary:after {
      content: "";
      width: 6px;
      height: 6px;
      border: solid var(--dim);
      border-width: 0 1.5px 1.5px 0;
      transform: rotate(-45deg);
    }
    details[open] summary:after {
      transform: rotate(45deg);
    }
    summary:hover strong,
    details[open] strong {
      color: var(--direct);
    }
    strong,
    .sub {
      display: block;
      overflow-wrap: anywhere;
    }
    strong {
      font-size: 0.95rem;
      font-weight: 640;
    }
    code,
    pre {
      font:
        0.84rem/1.6 ui-monospace,
        "SFMono-Regular",
        "Liberation Mono",
        monospace;
      overflow-wrap: anywhere;
      white-space: pre-wrap;
    }
    summary code {
      display: -webkit-box;
      -webkit-line-clamp: 2;
      -webkit-box-orient: vertical;
      overflow: hidden;
    }
    .body {
      padding: 0 20px 18px;
    }
    .body p {
      font-size: 0.9rem;
      max-width: 100%;
      margin-top: 12px;
      overflow-wrap: anywhere;
    }
    pre {
      color: var(--ink);
      background: var(--bg);
      padding: 13px 15px;
      border-radius: 7px;
      margin: 6px 0;
    }
    .command {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      background: var(--bg);
      border-radius: 7px;
      padding: 8px 10px;
      gap: 6px;
    }
    .command pre {
      flex: 1 1 24rem;
      min-width: 0;
      margin: 0;
      padding: 5px;
    }
    .command button {
      font-size: .85rem;
      min-height: 36px;
    }
    .starter {
      display: flex;
      gap: 10px 18px;
      flex-wrap: wrap;
      align-items: center;
      margin: 14px 0;
    }
    .starter button {
      background: var(--direct);
      color: var(--paper);
      font-weight: 620;
      padding: 10px 16px;
      border-color: transparent;
    }
    .starter button:hover {
      filter: brightness(1.12);
    }
    .starter span {
      font-size: 0.88rem;
      overflow-wrap: anywhere;
    }
    .body small {
      display: block;
      font: 0.76rem/1.4 monospace;
      overflow-wrap: anywhere;
      margin-top: 4px;
    }
    h2 {
      font-size: 0.94rem;
      font-weight: 625;
      margin: 18px 0 4px;
    }
    #more {
      display: block;
      margin: 16px auto;
    }
    #more[hidden] {
      display: none;
    }
    #empty {
      padding: 32px;
      text-align: center;
      max-width: none;
    }
    footer {
      margin-top: 26px;
      align-items: baseline;
    }
    @media (max-width: 760px) {
      summary {
        grid-template-columns: minmax(0, 1fr) auto 9px;
        padding: 14px;
        gap: 9px;
      }
      summary code {
        grid-row: 2;
        grid-column: 1/-1;
        font-size: 0.8rem;
      }
      .body {
        padding: 0 14px 14px;
      }
      #key {
        gap: 5px 14px;
      }
      #groups {
        gap: 9px 15px;
      }
      #groups button {
        font-size: 0.83rem;
      }
      #summary {margin: 14px 0;}
      #summary span {font-size: .77rem;line-height: 1.35;}
      #summary b {font-size: clamp(.94rem,4.6vw,1.3rem);}
      #summary button {align-self: stretch;}
      .tools {
        margin-top: 20px;
      }
      .tools input {
        flex-basis: 100%;
      }
      .tools select {
        flex: 1 1 80px;
        width: 30%;
        max-width: 100%;
        padding-inline: 5px;
        font-size: 0.85rem;
      }
      #meta {
        display: none;
      }
      header {
        padding: 14px 0;
      }
      h1 {
        margin-top: 24px;
      }
      #intro, #method { font-size: .88rem; }
    }
  </style>
  <header>
    <span
      ><svg
        viewBox="0 0 24 24"
        stroke="currentColor"
        fill="none"
        stroke-width="2"
        stroke-linecap="round"
        stroke-linejoin="round"
        aria-hidden="true"
      >
        <rect x="2" y="3" width="20" height="18" rx="4" />
        <path d="m7 9 3 3-3 3m6 0h4" /></svg
      >py2page <small id="release"></small
    ></span>
    <button id="lang"></button>
  </header>
  <main>
    <h1 id="title"></h1>
    <p id="intro"></p>
    <nav id="groups"><button id="all"></button><button id="audit"></button><button id="early"></button></nav>
    <section id="summary"></section>
    <small id="comparison"></small>
    <div id="chart" aria-hidden="true"></div>
    <section id="key"></section>
    <p id="method"></p>
    <div class="tools">
      <input id="query" type="search" autocomplete="off" spellcheck="false" />
      <select id="family"></select
      ><select id="filter"></select
      ><select id="sample"></select>
    </div>
    <div class="line"><span id="found" role="status"></span><button hidden id="clear"></button><span id="meta"></span></div>
    <div id="results"></div>
    <button id="more"></button>
  </main>
  <footer id="foot"></footer>
  <script type="application/json" id="data">
    __REPORT__
  </script>
  <script id="examples" type="application/json">__STARTERS__</script>
  <script>
    "use strict";
    const data = JSON.parse(document.getElementById("data").textContent);
    const kits = JSON.parse(document.getElementById("examples").textContent);
    const $ = (id) => document.getElementById(id);
    const el = (name, txt, cls) => {
      const node = document.createElement(name);
      if (txt !== undefined) node.textContent = txt;
      if (cls) node.className = cls;
      return node;
    };
    let zh = navigator.language.toLowerCase().startsWith("zh"),
      limit = 40,
      group = "all";
    const t = (en, cn) => (zh ? cn : en);
    const labels = {
      archive: ["Unsupported archive layout or size", "压缩包结构或体积不受支持"],
      private: ["Input blocked by file checks", "样本未通过文件检查"],
      cache: ["Missing build cache entry", "构建缓存缺失"],
      exit: ["Unexpected exit code", "退出码与预期不符"],
      usage: ["Check the command or input mode", "检查命令或输入方式"],
      direct: ["As given", "原命令直接通过"],
      adapted: ["Auto-retry", "自动重试"],
      automatic: ["With --adapt", "含自动调整"],
      ready: ["All verified", "全部通过项"],
      manual: ["Manual changes", "需手动调整"],
      dynamic: ["Needs --js-codegen", "需动态执行 JS"],
      configured: ["Settings", "调整配置"],
      command: ["New example", "更换示例"],
      version: ["New version", "更换版本"],
      engine: ["Alternate engine", "改用浏览器引擎"],
      failed: ["Failed", "未通过"],
      pass: ["Verified", "已验证"],
      build: ["Build failed", "构建失败"],
      page: ["Page error", "页面异常"],
      inputs: ["Missing or invalid input", "输入缺失或无效"],
      runtime: ["Execution failed", "运行失败"],
      network: ["External request detected", "检测到外部请求"],
      download: ["Download failed", "下载失败"],
      content: ["Downloaded result missing or incorrect", "下载结果缺失或不符"],
      argv: ["Different arguments", "参数与示例不符"],
      codegen: ["Dynamic JavaScript blocked", "动态 JavaScript 受限"],
      binary: ["Platform-specific code unavailable", "缺少当前平台的原生代码"],
      package: ["No compatible package", "缺少兼容的软件包"],
      entry: ["Missing or ambiguous entry point", "缺少入口或存在多个候选入口"],
      process: ["Process or thread unavailable", "进程或线程不可用"],
      module: ["Required module unavailable", "缺少所需模块"],
      timeout: ["Time limit reached", "执行超时"],
    };
    const label = (k) => (labels[k] ? t(...labels[k]) : k);
    const autoOnly = (r) => r.settings?.adapt === true && Object.keys(r.settings).length === 1;
    const automaticPass = (r) => r.status === "direct" || (autoOnly(r) && r.followup?.stage === "pass");
    const verified = (r) => r.status !== "failed";
    const matchesFilter = (r, mode) => {
      switch (mode) {
        case "automatic": return automaticPass(r);
        case "ready": return verified(r);
        case "manual": return verified(r) && !automaticPass(r);
        case "dynamic": return verified(r) && r.settings?.js_codegen;
        default: return !mode || r.status === mode;
      }
    };
    function filterBy(mode) {
      const field = $("filter");
      field.value = field.value === mode ? "" : mode;
      limit = 40;
      render();
    }
    function total(mode, amount, denominator, text) {
      const button = el("button");
      button.setAttribute("aria-pressed", String($("filter").value === mode));
      button.dataset.mode = mode;
      button.append(el("b", amount + " / " + denominator), el("span", text));
      button.onclick = () => {
        filterBy(mode);
        $("summary").querySelector('[data-mode="' + mode + '"]')?.focus({preventScroll:true});
      };
      return button;
    }
    const statuses = ["direct", "adapted", "configured", "command", "version", "engine", "failed"];
    const npm = (r) => r.suite.startsWith("npm");
    const family = (r) => (npm(r) ? "npm" : "Python");
    const names = (r) =>
      [r.package, r.command, r.settings?.example, r.suite, r.version, r.settings?.version, r.build, r.followup?.replacement, r.followup?.output, r.first?.output, ...r.files]
        .join(" ")
        .toLowerCase();
    const tasks = [...data.tasks].sort((a, b) => a.package.localeCompare(b.package, "en"));
    function choices(id, list) {
      const select = $(id),
        old = select.value;
      select.setAttribute("aria-label", list[0][1]);
      select.replaceChildren(...list.map(([value, text]) => new Option(text, value)));
      select.value = old;
    }
    function localize() {
      document.documentElement.lang = zh ? "zh-CN" : "en";
      $("lang").textContent = t("中文", "English");
      $("release").textContent = "v" + data.version;
      $("title").textContent = t("Which commands work offline?", "哪些命令可以离线运行？");
      document.title = "py2page · " + $("title").textContent;
      $("intro").textContent = t(
        "Each pass has checked arguments, an expected exit code and a verified download in offline Chromium. Expand a passing task to get its example.",
        "在 Chromium 断网环境下核对参数、退出码和实际下载内容。展开通过的任务，可下载示例或用一条命令试用。",
      );
      $("query").placeholder = t("Search packages or commands", "搜索包名、命令或文件");
      $("query").setAttribute("aria-label", $("query").placeholder);
      choices("family", [
        ["", t("All ecosystems", "所有生态")],
        ["Python", "Python"],
        ["npm", "npm"],
      ]);
      const modes = ["ready",...(data.automatic ? ["automatic","manual"] : []),"dynamic",...statuses];
      choices("filter", [["", t("All results", "所有结果")], ...modes.map((s) => [s, label(s)])]);
      $("clear").textContent = t("Clear filters","清空筛选");
      choices("sample", [
        ["", t("Sample only", "仅用样本")],
        ["pass", t("Passed with sample", "仅样本通过")],
        ["fail", t("Failed with sample", "仅样本失败")],
        ["skip", t("Not tested", "未测试")],
      ]);
      $("groups").setAttribute("aria-label", t("Test group", "测试组"));
      $("all").textContent = t("All tasks", "全部任务");
      $("audit").textContent = t("Unseen", "独立测试");
      $("early").textContent = t("Retested", "历史对照");
      $("meta").textContent = "Chromium " + data.chromium + " · file:// · " + data.date;
      $("foot").textContent =
        t(
          "These tasks cover selected local workflows. Results apply to the tested versions and inputs only. No-example tests use a subset of simple file and standard input tasks.",
          "测试覆盖选定的本地任务，结论仅适用于实测版本和输入。无示例测试只覆盖部分单文件和标准输入任务。",
        ) +
        "  " +
        data.date;
      $("more").textContent = t("Show more", "显示更多");
      render();
    }
    function evidence(body, run) {
      if (run.stage !== "pass") {
        body.append(el("p", [...new Set([run.stage, run.reason])].filter(Boolean).map(label).join(" · ")));
        return;
      }
      const info = [
        run.output,
        run.bytes.toLocaleString() + " B",
        t("Exit ", "退出码 ") + run.rc,
        "HTML " + (run.html / 1048576).toFixed(2) + " MiB",
      ];
      if (run.python) info.push("Python " + run.python, "Pyodide " + run.pyodide);
      body.append(el("p", info.join(" · ")), el("small", "SHA-256  " + run.sha256));
      if (run.applied?.length) body.append(el("pre", run.applied.join(" ")));
      if (run.sourceFallbacks?.length)
        body.append(
          el(
            "p",
            t("Python sources without native extensions", "使用纯 Python 后备实现") +
              " · " +
              run.sourceFallbacks.join(", "),
          ),
        );
      if (run.omitted?.length)
        body.append(el("p", t("Omitted dependencies", "略过的依赖") + " · " + run.omitted.join(", ")));
    }
    function command(text) {
      const box = el("div", undefined, "command");
      const code = el("pre", text);
      const copy = el("button", t("Copy command", "复制命令"));
      copy.setAttribute("aria-live", "polite");
      let timer;
      copy.onclick = async () => {
        clearTimeout(timer);
        try {
          await navigator.clipboard.writeText(text);
          copy.textContent = t("Copied", "已复制");
        } catch {
          const selection = getSelection();
          selection.selectAllChildren(code);
          copy.textContent = t("Selected · copy manually", "已选中，请手动复制");
        }
        timer = setTimeout(() => copy.textContent = t("Copy command", "复制命令"), 2500);
      };
      box.append(code, copy);
      return box;
    }
    function starter(r) {
      const id = (npm(r) ? "npm-" : "python-") +
        r.package.replace(/^@/, "").replace(/[^A-Za-z0-9._-]+/g, "-");
      const encoded = kits[id];
      if (!encoded) throw Error("Missing starter project " + id);
      const box = el("div", undefined, "starter");
      const save = el("button", t("Download example", "下载示例包") + " ↓");
      save.addEventListener("click", () => {
        const bytes = Uint8Array.from(atob(encoded), (c) => c.charCodeAt(0));
        const link = el("a");
        link.href = URL.createObjectURL(new Blob([bytes], { type: "application/zip" }));
        link.download = id + ".zip";
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 15000);
      });
      box.append(save, el("span", t(
        "Unzip, install the builder, then run in the example folder",
        "解压并安装构建工具，在示例文件夹中运行",
      )));
      const snippet = command("py2page build -c page.toml -o app.html");
      const run = "py2page demo " + id + (zh ? " --language zh" : "") +
        (r.settings?.js_codegen ? " --js-codegen" : "");
      const quick = el("h2", t("Try the installed example", "安装构建器后可直接试用"));
      const parts = [quick, command(run + " --open")];
      if (r.settings?.js_codegen)
        parts.unshift(el("p", t(
          "This example evaluates JavaScript. Only use trusted code and inputs.",
          "此示例会动态执行 JavaScript。仅使用可信代码和输入。",
        ),"notice"));
      return [...parts, box, snippet];
    }
    function details(r) {
      const node = el("details"),
        line = el("summary"),
        title = el("div"),
        badge = el("span", label(r.status), "status");
      title.append(el("strong", r.package), el("span", family(r) + " · " + r.version, "sub"));
      if (r.settings?.js_codegen) title.lastChild.textContent += " · --js-codegen";
      badge.style.setProperty("--tone", "var(--" + r.status + ")");
      line.append(title, el("code", r.command), badge);
      node.dataset.key = r.suite + "/" + r.package;
      node.append(line);
      node.addEventListener("toggle", () => {
        if (!node.open || node.children.length > 1) return;
        const body = el("div", undefined, "body");
        const inputs = [...r.files, ...(r.stdin ? ["standard-input.txt → stdin"] : [])];
        body.append(el("p", [r.suite, ...inputs].join(" · ")), el("pre", r.command));
        if (r.followup?.replacement)
          body.append(el("p", t(
            "The example uses a matching browser engine. Only the listed operation was checked.",
            "此示例使用同版本浏览器引擎，仅验证了列出的操作。",
          ) + " · " + r.followup.replacement,"notice"));
        if (r.build) body.append(...starter(r));
        if (r.firstSeen) {
          body.append(el("h2", t("Original trial", "最初的独立测试")));
          evidence(body, r.firstSeen);
          body.append(el("h2", t("Current trial", "当前复测")));
        }
        evidence(body, r.first);
        const cmd =
          "python tests/compat/run.py --suite " +
          r.suite +
          " --timeout 180 --fast-start --keep build/pages --report build/one.jsonl ";
        const automatic = autoOnly(r) ? r.followup : r.automaticFailure;
        if (automatic) {
          body.append(el("h2", t("Automatic retry", "自动重试") + " · --adapt"));
          evidence(body, automatic);
        }
        if (r.followup && !autoOnly(r)) {
          body.append(
            el("h2", t("Follow-up settings", "复测配置")),
            el("pre", JSON.stringify(r.settings, null, 2)),
          );
          evidence(body, r.followup);
        }
        if (r.build) {
          body.append(el("h2", t("Build with your own files", "使用自己的文件构建")), command(r.build));
          if (inputs.length)
            body.append(
              el(
                "p",
                t(
                  "Use the filenames above. For stdin, put the sample text in standard-input.txt before building.",
                  "请使用上面的文件名。如果有标准输入，先把示例文本保存到 standard-input.txt。",
                ),
              ),
            );
        }
        if (r.defaultStage)
          body.append(el("p", t("Without an example", "不提供示例命令") + " · " + label(r.defaultStage)));
        body.append(
          el("h2", t("Reproduce from the checkout", "在源码根目录复现")),
          el("pre", cmd + r.package),
        );
        if (automatic)
          body.append(el("pre", cmd.replace("one.jsonl", "automatic.jsonl") + "--adapt " + r.package));
        if (r.followup && !autoOnly(r))
          body.append(
            el(
              "pre",
              cmd.replace("one.jsonl", "retry.jsonl") +
                "--settings tests/compat/" +
                (npm(r) ? "npm-" : "") +
                "followups.json " +
                r.package,
            ),
          );
        if (r.defaultStage)
          body.append(el("pre", cmd.replace("one.jsonl", "default.jsonl") + "--defaults " + r.package));
        node.append(body);
      });
      return node;
    }
    function render() {
      const q = $("query").value.trim().toLowerCase(),
        eco = $("family").value,
        s = $("filter").value,
        mode = $("sample").value;
      const cohort = tasks.filter(
        (r) => group === "all" || (group === "audit" ? r.independent : r.firstSeen),
      );
      const subset = cohort.filter(
        (r) =>
          (!q || names(r).includes(q)) &&
          (!eco || family(r) === eco) &&
          (!mode || mode === (r.defaultStage ? (r.defaultStage === "pass" ? "pass" : "fail") : "skip")),
      );
      const matched = subset.filter((r) => matchesFilter(r, s));
      for (const id of ["all", "early", "audit"]) $(id).setAttribute("aria-pressed", String(group === id));
      const n = subset.length;
      const direct = subset.filter((r) => r.status === "direct").length;
      const earlier = subset.filter((r) => r.firstSeen?.stage === "pass").length;
      const scores = [total("direct", direct, n, t("As given", "直接通过"))];
      if (data.automatic) scores.push(total("automatic",subset.filter(automaticPass).length,n,t("With --adapt", "含自动调整")));
      if (group !== "audit") scores.push(total("ready",subset.filter(verified).length,n,t("All verified", "含手动配置")));
      $("summary").replaceChildren(...scores);
      $("comparison").textContent = group === "early"
        ? t("Original first pass", "最初直接通过") + " · " + earlier + " / " + n
        : "";
      $("clear").hidden = !(q || eco || s || mode);
      $("method").textContent =
        group === "audit"
          ? t("Commands and checks were fixed before this run. Test mistakes count as failures. Automatic retries keep the same inputs and checks.",
              "命令和验收条件在测试前固定。用例错误也计入失败，自动重试沿用原命令、输入和验收条件。")
          : group === "early"
            ? t("These tasks have since informed development. Expand a row to compare its first result with this release.",
                "这批任务已用于改进工具。展开一行即可对照最初的测试结果和本次复测。")
            : t("Counts are cumulative. Automatic retries can use a matching browser engine. Manual changes may include another command or version.",
                "上方数字逐列累计。自动调整可使用同版本浏览器引擎，手动配置可能更换命令或版本。");
      $("key").replaceChildren();
      $("chart").replaceChildren();
      for (const k of statuses) {
        const count = subset.filter((r) => r.status === k).length;
        if (!count) continue;
        const segment = el("div"),
          item = el("button", label(k));
        item.setAttribute("aria-pressed", String(s === k));
        item.onclick = () => {
          filterBy(k);
          Array.from($("key").children)
            .find((b) => b.textContent === item.textContent)
            ?.focus({ preventScroll: true });
        };
        segment.style.flexGrow = count;
        segment.style.background = "var(--" + k + ")";
        item.style.setProperty("--tone", "var(--" + k + ")");
        item.append(el("b", count));
        $("chart").append(segment);
        $("key").append(item);
      }
      $("found").textContent =
        matched.length + " " + t("matching tasks", "项匹配任务") + (s ? " · " + label(s) : "");
      const open = new Set(Array.from($("results").querySelectorAll("details[open]"), (node) => node.dataset.key));
      $("results").replaceChildren(...matched.slice(0, limit).map((r) => {
        const node = details(r);
        node.open = open.has(node.dataset.key);
        return node;
      }));
      if (!matched.length) {
        const p = el(
          "p",
          t(
            "No matches. Try a different package name or filter.",
            "没有匹配结果，请尝试其他包名或筛选条件。",
          ),
        );
        p.id = "empty";
        $("results").append(p);
      }
      $("more").hidden = matched.length <= limit;
    }
    for (const id of ["all", "early", "audit"])
      $(id).onclick = () => {
        group = id;
        limit = 40;
        for (const k of ["family", "filter", "sample", "query"]) $(k).value = "";
        render();
      };
    $("clear").onclick = () => { $(group).click(); $("query").focus(); };
    $("more").onclick = () => {
      limit += 40;
      render();
    };
    $("lang").onclick = () => {
      zh = !zh;
      localize();
    };
    for (const k of ["query", "family", "filter", "sample"])
      $(k).oninput = () => {
        limit = 40;
        render();
      };
    localize();
  </script>
</html>
