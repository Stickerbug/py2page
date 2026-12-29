// These controls are bundled only when at least one task accepts a file.
function refreshFileText(f, wrap, file) {
  wrap.querySelector(".file-text")?.remove();
  if (!file || !canEdit(file)) return;
  const editor = el("textarea", "file-text");
  try {
    editor.value = new TextDecoder("utf-8", { fatal: true }).decode(file.bytes);
  } catch {
    return;
  }
  editor.setAttribute("aria-label", file.name);
  editor.spellcheck = false;
  editor.oninput = () => {
    const bytes = encoder.encode(editor.value);
    files.set(f, { ...file, bytes, sample: false });
    wrap.querySelector(".meta span").textContent = byteSize(bytes.length);
    editor.setCustomValidity(bytes.length > limit ? t("File too large", "文件过大") : "");
    dirty();
  };
  wrap.append(editor);
}
function setupFileFields() {
  const source = files.values().next().value;
  const sql = $("fields").querySelector('[name="sql"]');
  if (source && !source.sample) fileSelected();
  if (sql)
    sql.onkeydown = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
        e.preventDefault();
        run();
      }
    };
}
function fileSelected() {
  // A sample query is unlikely to match another database. Leave a user's SQL alone.
  const sql = $("fields").querySelector('[name="sql"]');
  if (!sql || !spec.schemaQuery) return;
  const query = spec.fields.find((f) => f.key === "sql");
  if (sql.value === query.value) sql.value = spec.schemaQuery;
}
function clearFilePreview() {
  $("compare")?.remove();
  $("table-menu")?.remove();
}
function fileResult(result) {
  if (spec.name !== "sqlite3" || result.count == null) return;
  $("previewTitle").textContent = result.count + t(result.count === 1 ? " row" : " rows", " 行");
  if (!result.tables?.length) return;
  const menu = el("select", "table-menu");
  menu.id = "table-menu";
  const title = t("Browse table", "浏览数据表");
  menu.setAttribute("aria-label", title);
  menu.add(new Option(title, ""));
  for (const [i, name] of result.tables.entries()) menu.add(new Option(name, String(i)));
  $("raw").before(menu);
  menu.onchange = () => {
    if (!menu.value) return;
    const table = result.tables[Number(menu.value)];
    const sql = $("fields").querySelector('[name="sql"]');
    sql.value = 'SELECT * FROM "' + table.replaceAll('"', '""') + '"\nLIMIT 100;';
    dirty();
    run();
  };
}

function compareSizes(input, output) {
  const before = input.bytes.length,
    after = output.bytes.length;
  const box = el("div", "center size-summary");
  const percent = Math.round((1 - after / before) * 1000) / 10;
  const summary = percent > 0 ? t("smaller", "体积减少") : t("larger", "体积增加");
  box.append(el("strong", null, percent ? Math.abs(percent) + "%" : t("Same size", "大小相同")));
  if (percent) box.append(el("span", "muted", summary));
  for (const file of [input, output]) {
    const row = el("div", "size-row");
    const bar = el("div");
    bar.style.width = (100 * file.bytes.length) / Math.max(before, after) + "%";
    row.append(el("span", null, file.name), el("b", null, byteSize(file.bytes.length)), bar);
    box.append(row);
  }
  $("canvas").replaceChildren(box);
}
function previewFile(file, output, note) {
  const name = file.name,
    extension = ext(name);
  if (output && files.size === 1 && ["br", "gz", "bz2", "xz", "zst", "zip"].includes(extension)) {
    const source = files.values().next().value;
    if (source?.bytes.length) {
      compareSizes(source, file);
      return true;
    }
  }
  if (spec.name === "sqlite3" && !output) {
    center(
      "grid",
      name,
      t("Run a query to see rows and browse tables.", "运行查询后可浏览数据表。"),
    );
    return true;
  }
  if (file.preview) {
    const view = documentView(file.preview);
    if (!view) return false;
    $("canvas").replaceChildren(view);
    note.push(t("Text preview", "正文预览"));
    return true;
  }
  const raster = ["png", "jpeg", "jpg", "webp", "bmp"];
  if (raster.includes(extension)) {
    const box = el("div", "center image"),
      img = el("img");
    const source = files.size === 1 ? files.values().next().value : null;
    const original = source && raster.includes(ext(source.name)) ? source : null;
    const imageUrl = (f) =>
      link(f.bytes, "image/" + (ext(f.name) === "jpg" ? "jpeg" : ext(f.name)));
    const finalUrl = imageUrl(file);
    let showingInput = false;
    img.alt = name;
    img.onload = () => {
      if (!img.isConnected) return;
      const info = [
        img.naturalWidth + " × " + img.naturalHeight,
        byteSize((showingInput ? original : file).bytes.length),
      ];
      if (output && !showingInput && original?.bytes.length > file.bytes.length) {
        const percent = Math.round((1 - file.bytes.length / original.bytes.length) * 100);
        if (percent > 0) info.push(t(percent + "% smaller", "减少 " + percent + "%"));
      }
      if (showingInput) info.unshift(t("Original", "原图"));
      $("details").textContent = info.join(" · ");
    };
    img.onerror = () => {
      if (img.isConnected) center("file", name, t("Preview unavailable", "无法预览"));
    };
    img.src = finalUrl;
    box.append(img);
    $("canvas").replaceChildren(box);
    if (output && original) {
      const sourceUrl = imageUrl(original);
      const compare = button(
        "",
        () => {
          showingInput = !showingInput;
          img.src = showingInput ? sourceUrl : finalUrl;
          img.alt = showingInput ? original.name : name;
          render();
        },
        "quiet",
      );
      compare.id = "compare";
      function render() {
        compare.replaceChildren(
          icon("swap", 16),
          showingInput ? t("Show result", "查看结果") : t("Original", "对比原图"),
        );
        compare.setAttribute("aria-pressed", String(showingInput));
        $("previewTitle").textContent = showingInput ? t("Original", "原图") : labels.preview;
      }
      render();
      $("raw").before(compare);
    }
    return true;
  }
  const mime = {
    mp4: "video/mp4",
    m4v: "video/mp4",
    mov: "video/quicktime",
    webm: "video/webm",
    mkv: "video/x-matroska",
    mp3: "audio/mpeg",
    wav: "audio/wav",
    ogg: "audio/ogg",
    flac: "audio/flac",
    m4a: "audio/mp4",
  }[extension];
  if (!mime) return false;
  const box = el("div", "center file-player");
  const player = el(mime.split("/")[0]);
  player.controls = true;
  player.playsInline = true;
  player.preload = "metadata";
  player.setAttribute("aria-label", name);
  player.onloadedmetadata = () => {
    if (player.isConnected && Number.isFinite(player.duration))
      $("details").textContent = [
        byteSize(file.bytes.length),
        player.duration.toFixed(2) + " s",
        player.videoWidth ? player.videoWidth + " × " + player.videoHeight : "",
      ]
        .filter(Boolean)
        .join(" · ");
  };
  player.onerror = () => {
    if (player.isConnected)
      center("file", name, t("This browser can't play the format.", "当前浏览器无法播放该格式。"));
  };
  player.src = link(file.bytes, mime);
  if (player.tagName === "AUDIO") box.append(icon("file", 28), el("strong", null, name));
  box.append(player);
  $("canvas").replaceChildren(box);
  return true;
}
