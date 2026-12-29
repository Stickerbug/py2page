// Build previews from text nodes and inert images. Never insert program output as HTML.
function link(bytes, type = "application/octet-stream") {
  const url = URL.createObjectURL(new Blob([bytes], { type }));
  urls.push(url);
  return url;
}
function releaseLinks() {
  if (bundle.pdf) clearPdf();
  for (const img of $("canvas").querySelectorAll("img")) {
    img.onerror = img.onload = null;
    img.removeAttribute("src");
  }
  for (const player of $("canvas").querySelectorAll("video,audio")) {
    player.onerror = null;
    player.pause();
    player.removeAttribute("src");
    player.load();
  }
  for (const url of urls) URL.revokeObjectURL(url);
  urls = [];
}
function center(name, title, detail) {
  const box = el("div", "center");
  box.append(icon(name, 32), el("strong", null, title), el("span", "muted", detail));
  $("canvas").replaceChildren(box);
}
function metadata(name, note, state) {
  $("filename").textContent = name;
  $("details").textContent = note;
  $("resultIcon").className = state;
  $("resultIcon").replaceChildren(icon(state, 21));
}
function cues(text) {
  const list = el("div", "cues");
  const stamps = /^(\d\d(?::\d\d)?:\d\d[,.]\d{3})\s*-->\s*(\d\d(?::\d\d)?:\d\d[,.]\d{3}).*$/m;
  for (const section of text.replace(/\r/g, "").split(/\n\n+/)) {
    const pair = section.match(stamps);
    if (!pair) continue;
    const row = el("div", "cue"),
      caption = el("div"),
      stamp = el("div", "stamp");
    stamp.append(pair[1], icon("right", 14), pair[2]);
    caption.append(stamp, el("p", null, section.slice(pair.index + pair[0].length).trim()));
    row.append(el("span", "index", String(list.childElementCount + 1).padStart(2, "0")), caption);
    list.append(row);
    if (list.childElementCount >= 150) break;
  }
  return list.childElementCount ? list : null;
}
function tablePreview(text, extension) {
  const table = el("table"),
    box = el("div");
  const header = text.split(/\r?\n/, 1)[0];
  const count = (s) => header.split(s).length;
  const delimiter =
    extension === "tsv" ? "\t" : [",", ";", "\t", "|"].sort((a, b) => count(b) - count(a))[0];
  let row = [],
    item = "",
    quoted = false;
  for (let i = 0; i <= text.length && table.rows.length < 100; i++) {
    const char = text[i] ?? "\n";
    if (char === '"') {
      if (quoted && text[i + 1] === '"') {
        item += '"';
        i++;
      } else quoted = !quoted;
    } else if (!quoted && (char === delimiter || char === "\n")) {
      if (row.length < 30) row.push(item);
      item = "";
      if (char === "\n") {
        if (row.length > 1 || row[0]) {
          const line = el("tr");
          row.unshift(table.rows.length || "");
          for (const value of row) line.append(el(table.rows.length ? "td" : "th", null, value));
          table.append(line);
        }
        row = [];
      }
    } else if (char !== "\r") item += char;
  }
  box.append(table);
  return table.rows.length ? box : null;
}
// Preview a single pipe table. Leave prose, escapes and inline markup as source.
function markdownTable(text) {
  const lines = text.trim().split(/\r?\n/);
  if (lines.length < 2 || lines.length > 101 || text.includes("\\|")) return null;
  const table = el("table");
  for (const [i, line] of lines.entries()) {
    if (!line.startsWith("|") || !line.endsWith("|")) return null;
    const cells = line
      .slice(1, -1)
      .split("|")
      .map((v) => v.trim());
    if (cells.length > 30 || (i && cells.length !== table.rows[0].cells.length - 1)) return null;
    if (i === 1) {
      if (!cells.every((s) => /^:?-+:?$/.test(s))) return null;
      continue;
    }
    const row = el("tr");
    for (const cell of [i ? i - 1 : "", ...cells]) row.append(el(i ? "td" : "th", null, cell));
    table.append(row);
  }
  const box = el("div");
  box.append(table);
  return box;
}

// An empty table plus one unambiguous JSON matrix is enough for a static
// preview. Do not run the page's data binding code or attach its controls.
function embeddedTable(content) {
  let matrix;
  const scalar = (v) => v === null || ["number", "boolean", "string"].includes(typeof v);
  for (const block of content.querySelectorAll('script[type="application/json" i]')) {
    let data;
    try {
      data = JSON.parse(block.textContent);
    } catch {
      continue;
    }
    const headers = data?.headers ?? data?.columns;
    const rows = data?.rows ?? data?.data;
    if (
      !Array.isArray(headers) ||
      !headers.length ||
      headers.length > 30 ||
      !headers.every(scalar) ||
      !Array.isArray(rows) ||
      !rows.every((row) => Array.isArray(row) && row.length === headers.length && row.every(scalar))
    )
      continue;
    if (matrix) return null;
    matrix = [headers, ...rows.slice(0, 100)];
  }
  if (!matrix) return null;
  const table = el("table");
  matrix.forEach((row, i) => {
    const line = el("tr");
    for (const item of row) line.append(el(i ? "td" : "th", null, item));
    table.append(line);
  });
  return table;
}

// Parse in an inert template only. Never copy a node, URL, style, attribute,
// custom element or event handler from the conversion to the live document.
function documentView(html) {
  const template = el("template");
  template.innerHTML = html.slice(0, 64000);
  const root = el("div", "page-text");
  const allowed = new Set(
    "h1 h2 h3 h4 h5 h6 p em strong b i u s ul ol li pre code blockquote table thead tbody tr th td hr br sup sub".split(
      " ",
    ),
  );
  const ignore = new Set(
    "script style iframe object embed template svg math link title head audio video canvas noscript select option button textarea".split(
      " ",
    ),
  );
  let nodes = 0;
  function append(parent, node, depth) {
    if (depth > 40 || ++nodes > 3000) return;
    if (node.nodeType === 3) {
      parent.append(node.data);
      return;
    }
    if (node.nodeType !== 1 || ignore.has(node.localName)) return;
    let container = parent;
    if (allowed.has(node.localName)) {
      container = el(node.localName);
      parent.append(container);
    }
    for (const child of node.childNodes) append(container, child, depth + 1);
  }
  for (const node of template.content.childNodes) append(root, node, 0);
  const tables = root.querySelectorAll("table");
  if (tables.length === 1 && !tables[0].rows.length && !tables[0].textContent.trim()) {
    const table = embeddedTable(template.content);
    if (table) tables[0].replaceWith(table);
  }
  if (!root.textContent.trim()) return null;
  if (nodes > 3000 || html.length >= 64000)
    root.append(el("p", "muted", t("Partial preview", "部分预览")));
  return root;
}

function records(text) {
  let value;
  try {
    value = JSON.parse(text);
  } catch {
    return null;
  }
  const record = (v) => v && typeof v === "object" && !Array.isArray(v);
  const rows = Array.isArray(value) ? value : [value];
  if (!rows.length || rows.length > 100 || !rows.every(record)) return null;
  const columns = [...new Set(rows.flatMap(Object.keys))];
  if (!columns.length || columns.length > 24) return null;
  const box = el("div");
  const display = (v) => (typeof v === "string" ? v : JSON.stringify(v));
  if (Array.isArray(value)) {
    const table = el("table");
    const header = el("tr");
    header.append(el("th", null, ""));
    for (const key of columns) header.append(el("th", null, key));
    table.append(header);
    rows.forEach((row, index) => {
      const line = el("tr");
      line.append(el("td", null, index + 1));
      for (const key of columns) {
        const content = Object.hasOwn(row, key) ? display(row[key]) : "";
        const cell = el("td", null, content);
        cell.title = content;
        line.append(cell);
      }
      table.append(line);
    });
    box.append(table);
  } else {
    const list = el("dl", "records");
    for (const key of columns)
      list.append(el("dt", null, key), el("dd", null, display(value[key])));
    box.append(list);
  }
  return box;
}
function codePreview(text) {
  const code = el("div", "code");
  for (const line of text.split(/\r?\n/, 501)) {
    code.append(el("div", null, line || " "));
  }
  return code;
}
function textPresentation(text, extension, output, name, length) {
  if (["srt", "vtt"].includes(extension)) return cues(text);
  if (["csv", "tsv"].includes(extension)) {
    if (spec.fileTool && spec.name === "sqlite3" && !spec.fields.some((f) => f.value === "-header"))
      return null;
    return tablePreview(text, extension);
  }
  if (spec.entry.preview && output && spec.workspace)
    return resultPreview(text, spec.entry.preview);
  const infer = output && (extension === "txt" || !extension);
  if (
    ["html", "htm"].includes(extension) ||
    (infer && /^\s*<(?:!doctype html|html|article|main|p|ul|ol|pre|table|h[1-6])\b/i.test(text))
  )
    return documentView(text);
  if (length > 64000) return null;
  if (extension === "json" || (infer && /^\s*[\[{]/.test(text))) {
    try {
      if (spec.media && name === "formats.json") return mediaFormats(text);
      return records(text);
    } catch {
      // Deeply nested values may be readable but exceed JSON.stringify recursion.
      return null;
    }
  }
  if (["md", "markdown"].includes(extension)) return markdownTable(text);
  return null;
}
function showFile(file, output = false) {
  current = { file, output };
  const { name, bytes } = file;
  const extension = ext(name);
  const canvas = $("canvas");
  canvas.scrollTop = canvas.scrollLeft = 0;
  tooltip($("copy"), "copy", labels.copy);
  $("copy").hidden = $("raw").hidden = true;
  const length = file.blob?.size ?? bytes.byteLength;
  const note = [output ? labels.output : labels.input, byteSize(length)];
  const git = output && spec.engine?.abi === "xdiff";
  if (output && currentResult.rc && !git) note.push(t("Exit ", "退出码 ") + currentResult.rc);
  if (output) {
    if ($("save").hidden) $("save").href = link(file.blob || bytes);
    $("save").hidden = false;
    $("save").download = name.split("/").pop();
    if (spec.media) showMediaFolder();
  }
  if (git) gitPreview(file, note);
  else if (!length) center("file", t("Empty file", "空文件"), name);
  else if (spec.fileTool && previewFile(file, output, note)) {
    // The adapter rendered an inert preview. Use shared download controls below.
  } else if (
    bundle.pdf &&
    spec.pdfPreview !== false &&
    extension === "pdf" &&
    length <= 16 * 1024 * 1024
  ) {
    previewPdf(file);
  } else if (spec.media && ["mp4", "webm", "m4a", "weba"].includes(extension)) {
    mediaPlayer(file);
  } else if (["svg", "png", "jpg", "jpeg", "gif", "webp", "avif", "bmp"].includes(extension)) {
    const box = el("div", "image center"),
      img = el("img", extension);
    img.alt = name;
    img.onerror = () => {
      if (img.isConnected) center("file", name, t("Preview unavailable", "无法预览"));
    };
    img.src = link(bytes, "image/" + ({ svg: "svg+xml", jpg: "jpeg" }[extension] || extension));
    box.append(img);
    canvas.replaceChildren(box);
  } else if (
    bytes.subarray(0, 4096).includes(0) ||
    ["xlsx", "zip", "docx", "pdf"].includes(extension)
  ) {
    center(
      "file",
      name,
      output
        ? t("Download to open this format.", "请下载后查看。")
        : t("Run to preview the result.", "运行后可预览结果。"),
    );
  } else {
    const text = decoder.decode(bytes.subarray(0, 64000));
    const book =
      extension === "ipynb" &&
      typeof notebookView === "function" &&
      bytes.length <= 2 * 1024 * 1024 &&
      notebookView(bytes.length > 64000 ? decoder.decode(bytes) : text);
    const pretty = book || textPresentation(text, extension, output, name, bytes.length);
    $("raw").hidden = !pretty;
    $("raw").setAttribute("aria-pressed", String(raw));
    $("copy").hidden = false;
    const preview = (raw ? null : pretty) || codePreview(text);
    if (raw && pretty?.querySelector("table")) preview.classList.add("nowrap");
    canvas.replaceChildren(preview);
    if (
      ((!book || raw) && (bytes.length > 64000 || text.split("\n", 502).length > 501)) ||
      (pretty &&
        !raw &&
        (pretty.querySelectorAll("tr").length >= 100 || pretty.childElementCount >= 150))
    ) {
      note.push(t("Partial preview", "部分预览"));
    }
  }
  metadata(
    name,
    note.join(" · "),
    output && (!currentResult.rc || (git && spec.entry.operation === "diff")) ? "success" : "file",
  );
}

let currentResult;
function clearResult() {
  if (spec.media) hideMediaFolder();
  current = currentResult = null;
  releaseLinks();
  $("save").hidden =
    $("zip").hidden =
    $("raw").hidden =
    $("copy").hidden =
    $("filelist").hidden =
      true;
  $("filelist").replaceChildren();
  $("status").hidden = false;
  $("status").querySelector(".identity").hidden = false;
  $("save").removeAttribute("href");
  $("zip").removeAttribute("href");
  $("log").textContent = "";
  $("previewTitle").textContent = labels.preview;
  if (spec.fileTool) clearFilePreview();
}
function showInput() {
  if (spec.workspace) return folderPreview();
  if (spec.media) return mediaPreview();
  const first = files.values().next().value;
  if (first) showFile(first);
  else {
    $("status").hidden = true;
    center(
      "folder",
      labels.empty,
      t("Run the tool to see the result here.", "运行后，结果会显示在这里。"),
    );
  }
}
function showOutput(result) {
  currentResult = result;
  $("status").hidden = false;
  $("log").textContent = result.logs || "";
  if (spec.workspace && showWorkspaceStatus(result)) return;
  if (result.rc !== 0 && spec.engine?.abi !== "xdiff") {
    const diagnostic = (result.logs || "").trim().split("\n").pop().slice(0, 280);
    notify(t("Exit code ", "退出码 ") + result.rc + " · " + (diagnostic || labels.error));
  }
  if (!result.files.length) {
    $("status").hidden = true;
    center(
      "info",
      t("No output", "没有输出"),
      t("The tool produced no files or messages.", "程序未生成文件或消息。"),
    );
    return;
  }
  // Keep the example argv stable, but match a replacement file's basename on download.
  if (!result.zip && files.size === 1 && result.files.length === 1) {
    const [[field, source]] = files;
    const stem = (s) =>
      s
        .split("/")
        .pop()
        .replace(/\.[^.]+$/, "");
    const output = result.files[0];
    if (field.path && !source.sample) {
      const input = field.path.split("/").pop();
      const target = output.name.split("/").pop();
      const archive = (name) => ["br", "gz", "bz2", "xz", "zst", "zip"].includes(ext(name));
      if (archive(target) && stem(target) === input) {
        output.name = source.name + "." + ext(target);
      } else if (archive(input) && stem(input) === target && ext(source.name) === ext(input)) {
        output.name = stem(source.name) || target;
      } else if (stem(input) === stem(target) && ext(target)) {
        output.name = stem(source.name) + "." + ext(target);
      }
    }
  }
  function select(index) {
    releaseLinks();
    $("save").hidden = true;
    if (result.zip) {
      $("zip").hidden = false;
      $("zip").href = link(result.zip, "application/zip");
    }
    showFile(result.files[index], true);
  }
  if (result.files.length > 1) {
    $("status").querySelector(".identity").hidden = true;
    const menu = $("filelist");
    menu.hidden = false;
    result.files.forEach((file, i) => menu.add(new Option(file.name, String(i))));
    menu.onchange = () => select(Number(menu.value));
  }
  select(0);
  if (spec.fileTool) fileResult(result);
  $("live").textContent = t("Result ready", "结果已生成");
  if (!matchMedia("(min-width:761px)").matches && !result.auto) {
    $("preview").scrollIntoView({ block: "nearest" });
  }
}
