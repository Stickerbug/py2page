const bundle = JSON.parse($("bundle").textContent);
$("bundle").remove();
// Choose the entry before creating any controls or Worker. Only this tool's
// package versions, samples and sources enter the worker's message payload.
if (bundle.catalog) {
  const active =
    bundle.catalog.find(({ spec }) => spec.id === location.hash.slice(1)) || bundle.catalog[0];
  if (active.slots) loadToolAssets(active);
  Object.assign(bundle, active);
}
const spec = bundle.spec,
  zh = spec.language === "zh";
let needsRuntime = spec.mode === "lite";
for (const p of [...spec.packages, ...(spec.libraries || [])]) {
  const item = bundle.pool[p.sha256];
  bundle.assets[p.file] = item.asset;
  Object.assign(bundle.notices, item.notices);
}
delete bundle.pool;
if (bundle.pdf) Object.assign(bundle.notices, bundle.pdf.notices);
const t = (en, cn) => (zh ? cn : en);
const labels = {
  private: t("Runs locally", "本地运行"),
  settings: t("Settings", "设置"),
  preview: t("Preview", "预览"),
  reset: t("Reset", "重置"),
  cancel: t("Cancel", "取消"),
  download: t("Download", "下载"),
  advanced: t("More options", "更多设置"),
  command: t("Command & logs", "命令与日志"),
  sample: t("Sample file", "示例文件"),
  empty: t("Result preview", "结果预览"),
  raw: t("Raw", "原文"),
  copy: t("Copy text", "复制文本"),
  close: t("Close", "关闭"),
  run: spec.action || t("Run", "运行"),
  output: t("Output", "输出"),
  input: t("Input", "输入"),
  error: t("Check the input and try again.", "请检查输入后再试。"),
};
function byteSize(n) {
  return n < 1024
    ? n + " B"
    : n < 1048576
      ? (n / 1024).toFixed(1) + " KB"
      : (n / 1048576).toFixed(1) + " MB";
}
function decode(text) {
  if (text instanceof Uint8Array) return text;
  return Uint8Array.fromBase64
    ? Uint8Array.fromBase64(text)
    : Uint8Array.from(atob(text), (c) => c.charCodeAt(0));
}
const ext = (name) => (name.includes(".") ? name.split(".").pop().toLowerCase() : "");
const encoder = new TextEncoder(),
  decoder = new TextDecoder();
const controls = new Map(),
  files = new Map();
const limitMiB = spec.inputLimit ?? (spec.media ? 512 : 16);
const limit = limitMiB * 1024 * 1024;
let fileFields = spec.fields.filter((f) => f.kind === "file");
let job,
  timer,
  urls = [],
  current,
  raw = false;
function modal(title, ...nodes) {
  $("dialogtitle").textContent = title;
  $("content").replaceChildren(...nodes);
  $("dialog").showModal();
}
function setupHeader() {
  $("brand").textContent = spec.brand;
  if (needsRuntime) {
    const note = el(
      "p",
      "network-note",
      t(
        "Loads Python from jsDelivr. Your files stay on this device.",
        "从 jsDelivr 加载 Python，文件只在本机处理。",
      ),
    );
    $("subtitle").after(note);
  }
  if (!bundle.catalog) return;
  const picker = el("select");
  picker.id = "tool-picker";
  picker.setAttribute("aria-label", t("Switch tool", "切换工具"));
  picker.title = t("Switching tools clears the current session", "切换工具会清空当前输入与结果");
  const titles = bundle.catalog.map(({ spec }) => spec.title);
  for (const { spec: tool } of bundle.catalog) {
    const duplicate = titles.indexOf(tool.title) !== titles.lastIndexOf(tool.title);
    const label = duplicate ? tool.title + " (" + tool.id + ")" : tool.title;
    picker.add(new Option(label, tool.id, tool === spec, tool === spec));
  }
  delete bundle.catalog;
  const wrap = el("div", "select switcher");
  wrap.append(picker, icon("down", 16));
  $("brand").after(wrap);
  picker.onchange = () => {
    location.hash = picker.value;
  };
  // A full navigation drops the old interpreter, preview links and form state.
  window.addEventListener("hashchange", () => {
    stop();
    location.reload();
  });
}
function dialogAbout() {
  const list = spec.engine
    ? [
        (spec.engine.package || spec.name) + " " + spec.engine.version,
        spec.engine.url,
        "SHA-256 " + spec.engine.sha256,
        spec.engine.note,
      ]
    : [
        "Pyodide " + spec.pyodide,
        "Python " + spec.python,
        ...Object.values(bundle.remote).map((item) => item.url + "\n" + item.integrity),
        ...(spec.omitted
          ? [
              t("Task-only build · omitted dependencies", "限定任务构建 · 未包含的依赖") +
                "\n" +
                spec.omitted.join(", "),
            ]
          : []),
        ...(spec.libraries || []).map(
          (item) =>
            item.name +
            " " +
            item.version +
            " · " +
            item.file +
            (item.url ? "\n" + item.url : "") +
            "\nSHA-256 " +
            item.sha256,
        ),
        ...spec.packages.map(
          (w) =>
            w.name +
            " " +
            w.version +
            "\n" +
            w.url +
            "\nSHA-256 " +
            (w.sourceSha256 || w.sha256) +
            (w.sourceSha256 ? "\n" + t("Packed files", "打包文件") + " · SHA-256 " + w.sha256 : ""),
        ),
      ];
  const source = el(
    "pre",
    null,
    list.join("\n\n") +
      (spec.engine ? "" : "\n\nhttps://github.com/pyodide/pyodide/tree/" + spec.pyodide),
  );
  const licenses = Object.entries(bundle.notices).map(([label, text]) => {
    const d = el("details");
    const content = el("pre", null, typeof text === "string" ? text : "…");
    d.append(el("summary", null, label), content);
    if (text?.codec === "gzip")
      d.addEventListener(
        "toggle",
        async () => {
          try {
            const stream = new Blob([decode(text.data)])
              .stream()
              .pipeThrough(new DecompressionStream("gzip"));
            content.textContent = await new Response(stream).text();
          } catch {
            content.textContent = t("Could not read notices.", "无法读取许可说明。");
          }
        },
        { once: true },
      );
    return d;
  });
  if (bundle.sourceZip) {
    const download = el(
      "a",
      null,
      t("Download xdiff source and build scripts", "下载 xdiff 源码和构建脚本"),
    );
    download.href = "data:application/zip;base64," + bundle.sourceZip;
    download.download = "xdiff-source.zip";
    licenses.unshift(download);
  }
  modal(t("Components and licenses", "组件与许可"), source, ...licenses);
}
function fileBadge(name) {
  const box = el("span", "document");
  box.setAttribute("aria-hidden", "true");
  box.innerHTML =
    '<svg width="43" height="50" viewBox="0 0 43 50" fill="none"><path d="M6 6a5 5 0 0 1 5-5h17l13 13v30a5 5 0 0 1-5 5H11a5 5 0 0 1-5-5z" fill="#e1eaff" stroke="#91abff" stroke-width="1.3"/><path d="M28 1v9a4 4 0 0 0 4 4h9" stroke="#91abff" fill="#becfff" stroke-width="1.3"/><path d="M14 17h9m-9 5h18" stroke="#7f9bff" stroke-width="1.6" stroke-linecap="round"/></svg>';
  box.append(el("b", null, ext(name).toUpperCase().slice(0, 5) || "FILE"));
  return box;
}
function notify(text = "") {
  $("message").hidden = !text;
  $("message").textContent = text;
}
function canEdit(file) {
  return (
    file &&
    !file.blob &&
    file.bytes.length < 400000 &&
    /^(txt|vtt|srt|ass|csv|tsv|sql|md|markdown|rst|pyw?|[cm]?[jt]s|[jt]sx|html?|css|less|scss|json5?|xml|ya?ml|toml|log)$/i.test(
      ext(file.name),
    )
  );
}
function editFile(f) {
  const file = files.get(f);
  const area = el("textarea");
  area.value = decoder.decode(file.bytes);
  area.spellcheck = false;
  area.setAttribute("aria-label", file.name);
  modal(
    file.name,
    area,
    button(
      t("Apply changes", "应用修改"),
      () => {
        files.set(f, { ...file, bytes: encoder.encode(area.value), sample: false });
        $("dialog").close();
        controls.get(f).paint();
        dirty();
      },
      "primary",
    ),
  );
}
// Only inert, bounded raster images are shown as thumbnails. Use a private
// URL so clearing previous outputs does not invalidate the original image.
function originalImage(file, onError) {
  if (!file?.bytes || !/\.(?:png|jpe?g)$/i.test(file.name)) return;
  let mime;
  try {
    mime = checkRaster(file.bytes);
  } catch {
    return;
  }
  const image = el("img");
  const url = URL.createObjectURL(new Blob([file.bytes], { type: mime }));
  image.alt = "";
  image.decoding = "async";
  image.onload = () => URL.revokeObjectURL(url);
  image.onerror = () => {
    URL.revokeObjectURL(url);
    if (image.isConnected) onError(image);
  };
  image.src = url;
  return image;
}

function addFile(f, wrap) {
  let fileRevision = 0;
  const picker = el("input"),
    drop = button("", () => picker.click(), "drop");
  picker.type = "file";
  picker.hidden = true;
  picker.name = f.key;
  picker.accept = f.accept || "";
  picker.setAttribute("aria-label", f.label);
  drop.dataset.field = f.key;
  const edit = button(
    f.inline && spec.fileTool ? t("Expand editor", "展开编辑器") : t("Edit text", "编辑文本"),
    () => editFile(f),
  );
  const remove = button(t("Remove", "移除"), () => {
    fileRevision++;
    files.delete(f);
    paint();
    dirty();
  });
  const actions = el("div", "editrow");
  const original = button(t("View image", "查看原图"), () => {
    const file = files.get(f);
    const image = originalImage(file, (node) =>
      node.replaceWith(t("Preview unavailable", "无法预览")),
    );
    if (!image) return;
    image.alt = file.name;
    modal(file.name, image);
    $("dialog").addEventListener("close", () => image.remove(), { once: true });
  });
  actions.append(edit, original, remove);
  function paint() {
    const file = files.get(f),
      meta = el("span", "meta");
    const help = file
      ? (file.sample ? labels.sample + " · " : "") + byteSize(file.blob?.size ?? file.bytes.length)
      : f.hint ||
        (f.accept ? f.accept.toUpperCase() + " · " : "") + t("Up to ", "最大 ") + limitMiB + " MiB";
    const name = file ? file.name : t("Choose or drop a file", "点击选择或拖入文件");
    meta.append(el("strong", null, name), el("span", null, help));
    drop.dataset.ready = String(!!file);
    const thumbnail = originalImage(file, (node) => {
      node.replaceWith(fileBadge(name));
      original.hidden = true;
    });
    original.hidden = !thumbnail;
    drop.replaceChildren(thumbnail || (file ? fileBadge(name) : icon("upload", 26)), meta);
    if (file) drop.append(icon("swap", 20));
    drop.title = file ? t("Replace file", "替换文件") : name;
    drop.setAttribute("aria-label", drop.title + " · " + name);
    edit.hidden = !canEdit(file);
    remove.hidden = !file;
    if (f.inline && spec.fileTool) refreshFileText(f, wrap, file);
  }
  async function select(file) {
    if (!file) return;
    const revision = ++fileRevision;
    files.delete(f);
    paint();
    dirty();
    try {
      if (f.validate) f.validate(file);
      if (file.size > limit)
        throw Error(t("Maximum file size is ", "文件大小上限为 ") + limitMiB + " MiB");
      if (!file.size && !f.allowEmpty)
        throw Error(t("This file is empty. Choose another file.", "文件为空，请重新选择。"));
      if (
        f.accept &&
        f.accept
          .split(",")
          .every(
            (x) =>
              x.trim().startsWith(".") && !file.name.toLowerCase().endsWith(x.trim().toLowerCase()),
          )
      ) {
        throw Error(t("Choose a file of type ", "请选择此格式的文件 ") + f.accept);
      }
      // Preserve File references so a video never needs a full JS byte array.
      const body = spec.media
        ? { blob: file }
        : { bytes: new Uint8Array(await file.arrayBuffer()) };
      if (revision !== fileRevision || !picker.isConnected) return;
      files.set(f, { name: file.name, ...body });
      if (spec.fileTool) fileSelected();
      paint();
      dirty();
    } catch (e) {
      if (revision !== fileRevision || !picker.isConnected) return;
      files.delete(f);
      paint();
      dirty();
      notify(e.message);
    }
  }
  picker.onchange = () => {
    select(picker.files[0]);
    picker.value = "";
  };
  drop.ondragover = (e) => {
    e.preventDefault();
    drop.classList.add("over");
  };
  drop.ondragleave = () => drop.classList.remove("over");
  drop.ondrop = (e) => {
    e.preventDefault();
    drop.classList.remove("over");
    select(e.dataTransfer.files[0]);
  };
  controls.set(f, { paint, drop });
  wrap.firstChild.append(actions);
  wrap.append(picker, drop);
  paint();
}
function addColor(input, label, wrap, f) {
  const box = el("div", "color");
  const hex = el("input");
  hex.type = "text";
  hex.spellcheck = false;
  hex.autocomplete = "off";
  hex.required = true;
  hex.pattern = "#[a-fA-F0-9]{6}";
  hex.title = t("Enter a hex color like #FF7048", "输入十六进制颜色，如 #FF7048");
  hex.setAttribute("aria-label", f.label + t(" (hex)", "（十六进制）"));
  const swatches = el("div", "swatches");
  const presets = ["#ff7048", "#e83768", "#a44ed6", "#545de8", "#2197e8", "#0b997e", "#17334c"];
  const sync = (color) => {
    for (const item of swatches.children)
      item.setAttribute("aria-pressed", String(item.dataset.color === color));
  };
  for (const color of presets) {
    const swatch = button("", () => {
      input.value = color;
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
    swatch.dataset.color = color;
    swatch.style.setProperty("--swatch", color);
    swatch.title = color.toUpperCase();
    swatch.setAttribute("aria-label", f.label + " " + swatch.title);
    swatches.append(swatch);
  }
  input.oninput = () => {
    hex.value = input.value.toUpperCase();
    sync(input.value);
  };
  hex.oninput = (event) => {
    if (/^[a-fA-F0-9]{6}$/.test(hex.value)) hex.value = "#" + hex.value;
    if (hex.validity.valid) input.value = hex.value;
    sync(hex.value.toLowerCase());
    dirty(event);
  };
  input.value = f.value;
  input.oninput();
  box.append(input, hex);
  wrap.append(label, box, swatches);
}
function addControl(f, index, place) {
  if (["literal", "output"].includes(f.kind)) return;
  const wrap = el("div", "field"),
    label = el("label", null, f.label);
  if (f.pair) wrap.classList.add("paired");
  place.append(wrap);
  if (f.advanced) $("advanced").hidden = false;
  if (f.kind === "folder") return addFolder(f, wrap);
  if (f.kind === "file") {
    const single = fileFields.length === 1;
    const row = el("div", "row filelabel");
    row.append(
      el("span", "label", single && !f.customLabel ? t("Source file", "源文件") : f.label),
    );
    wrap.append(row);
    if (f.sample && Object.hasOwn(bundle.samples, f.sample))
      files.set(f, { name: f.sample, bytes: decode(bundle.samples[f.sample]), sample: true });
    addFile(f, wrap);
    return;
  }
  const kind = f.kind,
    id = "field" + index;
  const input = el(
    kind === "select" ? "select" : ["stdin", "textarea"].includes(kind) ? "textarea" : "input",
  );
  input.name = f.key;
  if (f.placeholder) input.placeholder = f.placeholder;
  input.id = id;
  input.autocomplete = "off";
  input.spellcheck = false;
  label.htmlFor = id;
  if (kind === "stdin" && !spec.engine) label.textContent = t("Input text", "输入文本");
  if (kind === "bool") {
    input.type = "checkbox";
    input.checked = !!f.value;
    label.className = "check";
    label.prepend(input);
    wrap.append(label);
  } else {
    input.required = !!f.required;
    if (input.tagName === "INPUT") input.type = kind;
    if (kind === "select") {
      if (!f.value)
        input.add(
          new Option(
            f.placeholder ? t("Default · ", "默认 · ") + f.placeholder : t("Choose…", "请选择…"),
            "",
          ),
        );
      for (const value of f.choices) {
        const fmt =
          value.length <= 5 && (/format|格式/i.test(f.label) || f.key === "--to")
            ? value.toUpperCase()
            : value;
        const names = new Map([
          [",", t("Comma (,)", "逗号 (,)")],
          [";", t("Semicolon (;)", "分号 (;)")],
          ["|", t("Pipe (|)", "竖线 (|)")],
          ["tab", t("Tab", "制表符")],
        ]);
        input.add(new Option(f.optionLabels?.[value] ?? names.get(value) ?? fmt, value));
      }
      const box = el("div", "select");
      box.append(input, icon("down", 17));
      wrap.append(label, box);
    } else if (kind === "number") {
      if (f.unit || f.displayUnit)
        label.append(document.createTextNode(" (" + (f.displayUnit || f.unit) + ")"));
      for (const k of ["min", "max", "step"]) if (f[k] != null) input[k] = f[k];
      const box = el("div", "numeric");
      function adjust(sign) {
        if (input.step === "any") {
          const n = Math.min(
            f.max ?? Infinity,
            Math.max(f.min ?? -Infinity, Number(input.value) + sign),
          );
          input.value = String(Number(n.toFixed(8)));
        } else {
          if (sign === 1) input.stepUp();
          else input.stepDown();
        }
        dirty();
      }
      box.append(
        tooltip(
          button("", () => adjust(-1), "icon"),
          "minus",
          t("Decrease ", "减少 ") + f.label,
        ),
        input,
        tooltip(
          button("", () => adjust(1), "icon"),
          "plus",
          t("Increase ", "增加 ") + f.label,
        ),
      );
      wrap.append(label, box);
    } else if (kind === "color") {
      addColor(input, label, wrap, f);
    } else wrap.append(label, input);
    input.value =
      kind === "stdin" && f.sample && bundle.samples[f.sample]
        ? decoder.decode(decode(bundle.samples[f.sample]))
        : kind === "stdin" && spec.engine
          ? (bundle.stdin ?? f.value)
          : f.value;
  }
  if (kind === "stdin") attachSource(label, input);
  if (f.suggest) {
    const list = el("datalist");
    if (f.suggest === "separator") {
      const hint = el("span", "muted");
      label.append(hint);
      const names = new Map([
        [",", t("Comma", "逗号")],
        [";", t("Semicolon", "分号")],
        [" ", t("Space", "空格")],
      ]);
      for (const [value, name] of names) list.append(new Option(name, value));
      input.oninput = () => {
        const name = names.get(input.value);
        hint.textContent = name ? " · " + name : "";
      };
      input.oninput();
    }
    list.id = id + "-choices";
    input.setAttribute("list", list.id);
    wrap.append(list);
  }
  if (f.help && !f.compactHelp) {
    const help = el("small", null, f.help);
    help.id = id + "-help";
    input.setAttribute("aria-describedby", help.id);
    wrap.append(help);
  }
  input.addEventListener("input", (e) => dirty(e, f));
  controls.set(f, input);
}

function invocation(validate = false) {
  if (spec.media) return mediaInvocation();
  const argv = [spec.entry.command],
    streams = {},
    inputs = [];
  let stdin = "",
    stdout = spec.stdout,
    cluster;
  // Keep short clusters intact, including a final attached or separate value.
  function push(f, token) {
    if (f.cluster && f.cluster === cluster) argv[argv.length - 1] += token.slice(1);
    else argv.push(token);
    cluster = f.cluster;
  }
  if (validate) validateGroups();
  for (const f of spec.fields) {
    if (f.uiOnly) continue;
    let field = controls.get(f);
    if (field && f.when && fieldBox(f).hidden) {
      if (!f.follow) continue;
      field = controls.get(spec.fields.find((other) => other.key === f.follow));
    }
    if (f.kind === "folder") {
      folderArgs(f, argv, inputs, validate);
      continue;
    }
    if (f.kind === "stdin") {
      stdin = field.value;
      continue;
    }
    if (f.kind === "bool") {
      if (f.fixed ? f.value : f.inverted ? !field.checked : field.checked) push(f, f.flag);
      else if (f.stdoutFormat) stdout = "output.txt";
      continue;
    }
    let value = f.value;
    if (f.kind === "file") {
      const file = files.get(f);
      if (!file && validate && f.required) {
        field.drop.focus();
        throw Error(t("Choose a source file first.", "请先选择源文件。"));
      }
      if (!file && !f.required) continue;
      value =
        f.path ||
        (file ? file.name.replace(/^[-.]+/, "_").replace(/[^\p{L}\d._ -]/gu, "_") : "<file>");
      if (file) {
        if (validate && inputs.some((x) => x.path === value))
          throw Error(t("Use different filenames.", "请使用不同的文件名。"));
        if (validate) inputs.push({ path: value, bytes: file.bytes });
      }
      if (f.implicit) continue;
      if (f.relative) value = "./" + value;
      if (f.uriPrefix) value = f.uriPrefix + value;
    } else if (field) {
      value = field.value;
      if (!value && !f.required) continue;
      if (f.kind === "color" && value === f.value?.toLowerCase()) value = f.value;
      if (value === f.omit) continue;
      if (f.tokens) {
        const token = f.tokens[value];
        if (token) push(f, token);
        continue;
      }
      if (f.unit) value += f.unit;
      if (f.prefix != null) value = f.prefix + value + f.suffix;
    }
    if (f.stdoutFormat)
      stdout =
        "output." + (f.stdoutFormat.includes(value.toLowerCase()) ? value.toLowerCase() : "txt");
    // Record positions after optional controls and short clusters have been resolved.
    if (f.stream) streams[f.stream] = argv.length;
    if (f.appendValue) argv[argv.length - 1] += value;
    else if (f.attached) push(f, f.flag + value);
    else if (f.join) push(f, f.flag + (f.join === ":" ? ":" : "=") + value);
    else {
      if (f.flag) push(f, f.flag);
      argv.push(value);
    }
  }
  return { config: { argv, stdin, entry: spec.entry, stdout, streams }, inputs };
}
function showCommand() {
  if (spec.media) {
    $("command").textContent = t("In-browser media processing", "在浏览器中处理媒体");
    return;
  }
  const cmd = invocation().config.argv;
  const quote = (s) =>
    /^[a-zA-Z0-9_.=:@/+-]+$/.test(s) ? s : "'" + s.replaceAll("'", "'\\''") + "'";
  const prefix =
    spec.entry.kind === "module"
      ? "python -m "
      : spec.sources.length && spec.entry.kind === "script"
        ? "python "
        : "";
  $("command").textContent = prefix + cmd.map(quote).join(" ");
}
