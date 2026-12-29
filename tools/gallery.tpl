<!doctype html>
<!-- py2page gallery -->
<html lang="en">
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <meta
    http-equiv="Content-Security-Policy"
    content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; font-src data:; img-src data:; base-uri 'none'; form-action 'none'"
  />
  <title>py2page · Offline gallery</title>
  <style>
    @font-face {
      font-family: Inter;
      src: url(data:font/woff2;base64,__FONT__) format("woff2");
      font-weight: 100 900;
      font-display: swap;
    }
    :root {
      color-scheme: light dark;
      --bg: #f6f7fa;
      --paper: #fff;
      --ink: #171f31;
      --muted: #53617a;
      --line: #dce2ec;
      --accent: #294fd9;
      --soft: #edf1ff;
      --hover: #f3f6ff;
      --stroke: #b2c2f9;
    }
    @media (prefers-color-scheme: dark) {
      :root {
        --bg: #10141e;
        --paper: #181e2b;
        --ink: #f2f5fc;
        --muted: #adb9d0;
        --line: #353d50;
        --accent: #a4b9ff;
        --soft: #283453;
        --hover: #212c41;
        --stroke: #536ca9;
      }
    }
    * {
      box-sizing: border-box;
    }
    body {
      margin: 0;
      background: var(--bg);
      font:
        15px/1.55 Inter,
        system-ui,
        sans-serif;
      color: var(--ink);
    }
    main,
    nav {
      width: min(1080px, 92%);
      margin: auto;
    }
    header {
      background: var(--paper);
      border-bottom: 1px solid var(--line);
    }
    nav,
    .brand,
    .actions,
    .bar,
    .heading,
    footer,
    details summary,
    .info {
      display: flex;
      align-items: center;
    }
    nav,
    footer,
    .heading,
    .bar,
    .info {
      justify-content: space-between;
      gap: 14px;
    }
    nav {
      min-height: 62px;
      padding: 8px 0;
    }
    .brand {
      gap: 9px;
      letter-spacing: -0.04em;
      font-size: 20px;
      font-weight: 720;
    }
    .brand svg {
      width: 26px;
      height: 26px;
    }
    button,
    a,
    input {
      font: inherit;
      color: inherit;
    }
    a {
      text-decoration: none;
    }
    button,
    .actions a {
      border: 1px solid var(--line);
      background: var(--paper);
      border-radius: 8px;
      font-weight: 550;
      padding: 7px 13px;
      cursor: pointer;
      font-size: 14px;
    }
    button:hover,
    .actions a:hover {
      border-color: var(--stroke);
      background: var(--hover);
    }
    .actions {
      gap: 12px;
    }
    .actions a {
      border-color: transparent;
      color: var(--accent);
    }
    :focus-visible {
      outline: 3px solid var(--accent);
      outline-offset: 3px;
    }
    [hidden] {
      display: none !important;
    }
    h1,
    h2,
    h3,
    p {
      margin: 0;
    }
    h1 {
      font-size: clamp(1.9rem, 4.4vw, 2.65rem);
      line-height: 1.2;
      letter-spacing: -0.045em;
      font-weight: 680;
      margin: 40px 0 9px;
    }
    #intro {
      color: var(--muted);
      font-size: 16px;
      max-width: 70ch;
    }
    #sets {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(231px, 1fr));
      gap: 18px;
      margin-top: 28px;
    }
    .collection,
    article {
      background: var(--paper);
      border: 1px solid var(--line);
      border-radius: 15px;
      min-width: 0;
      overflow: hidden;
    }
    .collection {
      display: flex;
      flex-direction: column;
      transition: border-color 0.16s;
    }
    .collection:hover {
      border-color: var(--stroke);
    }
    .preview {
      aspect-ratio: 1.66;
      overflow: hidden;
      background: #fff;
      border-bottom: 1px solid var(--line);
    }
    .preview img {
      width: 100%;
      display: block;
    }
    .details {
      padding: 17px 18px;
      display: flex;
      flex-direction: column;
      flex: 1;
    }
    h2 {
      font-size: 1.3rem;
      letter-spacing: -0.025em;
      font-weight: 660;
    }
    h3 {
      font-size: 1.1rem;
      letter-spacing: -0.02em;
      line-height: 1.38;
      font-weight: 650;
    }
    .details p {
      margin: 7px 0 17px;
      font-size: 14px;
      color: var(--muted);
      flex: 1;
    }
    .info {
      font-size: 13px;
      color: var(--muted);
      font-variant-numeric: tabular-nums;
    }
    .info b,
    .open {
      font-weight: 590;
      color: var(--accent);
      white-space: nowrap;
    }
    .collection:hover b,
    .app-link:hover .open {
      text-decoration: underline;
      text-underline-offset: 3px;
    }
    .bar {
      margin: 38px 0 14px;
      flex-wrap: wrap;
    }
    #query {
      min-width: 0;
      font-size: 15px;
      background: var(--paper);
      border: 1px solid var(--line);
      border-radius: 10px;
      padding: 10px 14px;
      width: min(100%, 370px);
    }
    #found {
      color: var(--muted);
      font-weight: 450;
      font-size: 14px;
      letter-spacing: 0;
    }
    .app-link {
      display: grid;
      gap: 14px;
      grid-template-columns: minmax(160px, 1.1fr) minmax(180px, 1.8fr) 82px 80px;
      align-items: center;
      padding: 17px 20px 4px;
    }
    .row + .row {
      border-top: 1px solid var(--line);
    }
    .row {
      padding-bottom: 10px;
    }
    .row:hover {
      background: var(--hover);
    }
    strong {
      font-size: 16px;
      font-weight: 620;
      letter-spacing: -0.015em;
      overflow-wrap: anywhere;
    }
    .item-desc,
    .meta,
    .origin,
    details {
      font-size: 13px;
      color: var(--muted);
      overflow-wrap: anywhere;
    }
    .meta,
    .open {
      text-align: right;
      font-size: 14px;
      font-variant-numeric: tabular-nums;
    }
    .origin {
      font-size: 12px;
      margin-top: 2px;
    }
    details {
      margin: 0 20px;
    }
    summary {
      list-style: none;
      gap: 7px;
      cursor: pointer;
      width: fit-content;
      min-height: 30px;
    }
    summary::-webkit-details-marker {
      display: none;
    }
    summary:before {
      display: inline-block;
      content: "";
      height: 6px;
      width: 6px;
      border-right: 1.5px solid;
      border-bottom: 1.5px solid;
      transform: rotate(-45deg);
    }
    details[open] summary:before {
      transform: rotate(45deg);
    }
    pre {
      font:
        13px/1.7 ui-monospace,
        monospace;
      white-space: pre-wrap;
      word-break: break-word;
      background: var(--bg);
      color: var(--ink);
      border-radius: 9px;
      padding: 14px;
      margin: 5px 0 10px;
      user-select: all;
    }
    #empty {
      padding: 20px;
    }
    footer {
      font-size: 13px;
      color: var(--muted);
      margin: 22px 0 40px;
      flex-wrap: wrap;
    }
    footer a {
      color: var(--accent);
    }
    @media (min-width: 801px) and (max-width: 1065px) {
      #sets:has(> :nth-child(4)) {
        grid-template-columns: repeat(2, minmax(0, 1fr));
      }
    }
    @media (max-width: 800px) {
      #sets {
        grid-template-columns: 1fr;
        gap: 12px;
      }
      .collection {
        display: grid;
        grid-template-columns: min(30vw, 185px) minmax(0, 1fr);
        align-items: center;
      }
      .preview {
        height: 100%;
        aspect-ratio: auto;
        display: grid;
        align-content: center;
        border: none;
        background: var(--paper);
        padding-left: 10px;
      }
      .details {
        padding: 13px;
      }
      .details p {
        font-size: 13px;
        margin: 4px 0 9px;
      }
      .app-link {
        grid-template-columns: 1fr auto;
        gap: 7px;
        padding: 14px 15px 5px;
      }
      .item-desc {
        grid-area: 2/1/3/3;
      }
      .meta {
        grid-area: 3/1;
        text-align: left;
        font-size: 12px;
      }
      .open {
        grid-area: 1/2;
      }
      .origin {
        font-size: 12px;
      }
      details {
        margin: 0 15px;
      }
      summary {
        min-height: 34px;
      }
      .bar {
        margin-top: 28px;
      }
      h1 {
        margin-top: 26px;
      }
    }
    @media (max-width: 600px) {
      .brand {
        font-size: 17px;
        gap: 6px;
      }
      .brand svg {
        width: 22px;
      }
      .actions {
        gap: 4px;
      }
      .actions a,
      button {
        font-size: 13px;
        padding: 7px;
      }
      h3 {
        font-size: 16px;
      }
      .info {
        flex-wrap: wrap;
        font-size: 12px;
        gap: 4px;
      }
      #query {
        width: 100%;
        font-size: 16px;
      }
      #sets {
        margin-top: 20px;
      }
    }
    @media (max-width: 370px) {
      .preview {
        display: none;
      }
      .collection {
        display: block;
      }
    }
  </style>
  <header>
    <nav>
      <div class="brand">
        <svg viewBox="0 0 26 26" fill="none" aria-hidden="true">
          <rect width="26" height="26" rx="6" fill="#3659eb" />
          <path
            d="m6 8 5 5-5 5m8 0h6"
            stroke="#fff"
            stroke-linecap="round"
            stroke-linejoin="round"
            stroke-width="2"
          />
        </svg>
        py2page
      </div>
      <div class="actions"><a id="report" href="compatibility.html"></a><button id="lang"></button></div>
    </nav>
  </header>
  <main>
    <h1 id="title"></h1>
    <p id="intro"></p>
    <section id="sets"></section>
    <div class="bar">
      <h2><span id="heading"></span> <span id="found" role="status"></span></h2>
      <input type="search" id="query" spellcheck="false" autocomplete="off" />
    </div>
    <article id="results"></article>
    <footer><span id="note"></span><a href="#title" id="up"></a></footer>
  </main>
  <script type="application/json" id="data">
    __DATA__
  </script>
  <script>
    const $ = (id) => document.getElementById(id);
    const data = JSON.parse($("data").textContent);
    const cardText = {
      mixed: [
        ["Five languages", "五种语言"],
        [
          "Draw a landscape, plot a chart, list files, total shipments or convert YAML.",
          "绘制山景和柱状图、列文件清单、汇总发货量或转换 YAML。",
        ],
      ],
      "text-tools": [
        ["Text tools", "文本处理"],
        [
          "Switch between YAML and JSON, render Markdown or query data with jq.",
          "双向转换 YAML 和 JSON，渲染 Markdown，用 jq 查询数据。",
        ],
      ],
      "web-tools": [
        ["Web tools", "网页开发"],
        [
          "Render Mermaid diagrams, compile Tailwind CSS or check code with Biome.",
          "绘制 Mermaid 图表、编译 Tailwind CSS 或用 Biome 检查代码。",
        ],
      ],
      toolbox: [
        ["Everyday tools", "日常工具"],
        [
          "Work with subtitles, Excel, CSV, SQL, colors and more in one file.",
          "在一个文件里处理字幕、Excel、CSV、SQL 和调色板等。",
        ],
      ],
    };
    let zh = navigator.language.toLowerCase().startsWith("zh");
    const t = (a, b) => (zh ? b : a);
    const size = (n) => (n >= 1048576 ? (n / 1048576).toFixed(2) + " MiB" : Math.round(n / 1024) + " KiB");
    function el(tag, text, cls) {
      const node = document.createElement(tag);
      if (text) node.textContent = text;
      if (cls) node.className = cls;
      return node;
    }
    function card(row) {
      const [title, description] = cardText[row.group];
      const link = el("a", "", "collection");
      link.href =
        row.file + (row.group === "toolbox" ? "#subtitles" + (row.language === "zh" ? ".zh" : "") : "");
      const preview = el("div", "", "preview"),
        img = el("img");
      img.src = data.previews[row.group + "-" + row.language];
      img.alt = "";
      preview.append(img);
      const box = el("div", "", "details"),
        info = el("div", "", "info");
      info.append(
        el("span", row.tools.length + t(" tools", " 个工具") + " · " + size(row.size)),
        el("b", t("Open →", "打开 →")),
      );
      box.append(el("h3", t(...title)), el("p", t(...description)), info);
      link.append(preview, box);
      return link;
    }
    function entry(r) {
      const box = el("section", "", "row"),
        link = el("a", "", "app-link");
      link.href = r.file;
      const name = el("div"),
        lang = r.language === "zh" ? "中文" : "English";
      name.append(el("strong", r.title), el("div", r.program + " · " + lang, "origin"));
      link.append(
        name,
        el("div", r.description, "item-desc"),
        el("div", size(r.size), "meta"),
        el("span", t("Open →", "打开 →"), "open"),
      );
      const details = el("details");
      details.append(el("summary", t("Build command", "构建命令")), el("pre", r.command));
      box.append(link, details);
      return box;
    }
    function filter() {
      const q = $("query").value.toLowerCase().trim();
      const matches = data.apps.filter((r) =>
        [r.title, r.command, r.program, r.description, r.file, ...r.aliases].some((x) =>
          x.toLowerCase().includes(q),
        ),
      );
      matches.sort((a, b) => (b.language === t("en", "zh")) - (a.language === t("en", "zh")));
      $("found").textContent = matches.length;
      $("results").replaceChildren(...matches.map(entry));
      if (!matches.length) {
        const empty = el(
          "p",
          t("No matching apps. Try a filename or a package name.", "没有匹配的应用，可以试试文件名或包名。"),
        );
        empty.id = "empty";
        $("results").append(empty);
      }
    }
    function render() {
      document.documentElement.lang = t("en", "zh-CN");
      document.title = "py2page · " + t("Offline gallery", "离线示例");
      $("lang").textContent = t("中文", "English");
      $("report").hidden = !data.report;
      $("report").textContent = t("Tested commands", "实测命令");
      $("title").textContent = t("Offline apps", "离线应用");
      $("intro").textContent = t(
        "Try a sample or use your own files. Everything runs in this browser.",
        "打开应用试用示例，也可以换成自己的文件。所有处理都在浏览器里完成。",
      );
      $("sets").replaceChildren(
        ...Object.keys(cardText)
          .map(
            (key) =>
              data.sets.find((r) => r.group === key && r.language === t("en", "zh")) ||
              data.sets.find((r) => r.group === key),
          )
          .filter(Boolean)
          .map(card),
      );
      $("sets").hidden = !data.sets.length;
      $("heading").textContent = t("Individual apps", "独立应用");
      $("query").placeholder = t("Search by tool, file or command", "搜索工具、文件或命令");
      $("query").setAttribute("aria-label", $("query").placeholder);
      $("note").textContent = t(
        "Run build commands from the source checkout. The first build needs internet access.",
        "在源码根目录运行构建命令。首次构建需要联网。",
      );
      $("up").textContent = t("Back to top ↑", "返回顶部 ↑");
      filter();
    }
    $("lang").onclick = () => {
      zh = !zh;
      render();
    };
    $("query").oninput = filter;
    render();
  </script>
</html>
