// Build previews from text nodes and inert images. Never insert program output as HTML.
function link(bytes, type = "application/octet-stream") {
  const url = URL.createObjectURL(new Blob([bytes], { type }));
  urls.push(url);
  return url;
}
function releaseLinks() {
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
function codePreview(text) {
  const code = el("div", "code");
  for (const line of text.split(/\r?\n/, 501)) {
    code.append(el("div", null, line || " "));
  }
  return code;
}
function showFile(file, output = false) {
  current = { file, output };
  const { name, bytes } = file;
  const extension = ext(name);
  const canvas = $("canvas");
  canvas.scrollTop = canvas.scrollLeft = 0;
  tooltip($("copy"), "copy", labels.copy);
  $("copy").hidden = $("raw").hidden = true;
  const note = [output ? labels.output : labels.input, byteSize(bytes.byteLength)];
  if (output && currentResult.rc) note.push(t("Exit ", "退出码 ") + currentResult.rc);
  if (output) {
    if ($("save").hidden) $("save").href = link(bytes);
    $("save").hidden = false;
    $("save").download = name.split("/").pop();
  }
  if (!bytes.length) center("file", t("Empty file", "空文件"), name);
  else if (["svg", "png", "jpg", "jpeg", "gif", "webp", "avif"].includes(extension)) {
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
    const pretty = ["srt", "vtt"].includes(extension)
      ? cues(text)
      : ["csv", "tsv"].includes(extension)
        ? tablePreview(text, extension)
        : null;
    $("raw").hidden = !pretty;
    $("raw").setAttribute("aria-pressed", String(raw));
    $("copy").hidden = false;
    canvas.replaceChildren((raw ? null : pretty) || codePreview(text));
    if (
      bytes.length > 64000 ||
      text.split("\n", 502).length > 501 ||
      (pretty &&
        !raw &&
        (pretty.querySelectorAll("tr").length >= 100 || pretty.childElementCount >= 150))
    ) {
      note.push(t("Partial preview", "部分预览"));
    }
  }
  metadata(name, note.join(" · "), output && !currentResult.rc ? "success" : "file");
}

let currentResult;
function clearResult() {
  current = currentResult = null;
  releaseLinks();
  $("save").hidden = $("zip").hidden = $("raw").hidden = $("copy").hidden = $("filelist").hidden = true;
  $("filelist").replaceChildren();
  $("status").hidden = false;
  $("status").querySelector(".identity").hidden = false;
  $("save").removeAttribute("href");
  $("zip").removeAttribute("href");
  $("log").textContent = "";
  $("previewTitle").textContent = labels.preview;
}
function showInput() {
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
  if (result.rc !== 0) {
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
  if (files.size === 1 && result.files.length === 1) {
    const [[field, source]] = files;
    const stem = (s) =>
      s
        .split("/")
        .pop()
        .replace(/\.[^.]+$/, "");
    const output = result.files[0];
    if (field.path && !source.sample && stem(field.path) === stem(output.name) && ext(output.name)) {
      output.name = stem(source.name) + "." + ext(output.name);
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
  $("live").textContent = t("Result ready", "结果已生成");
  if (!matchMedia("(min-width:761px)").matches && !result.auto) {
    $("preview").scrollIntoView({ block: "nearest" });
  }
}
