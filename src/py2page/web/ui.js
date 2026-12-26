"use strict";
const $ = (id) => document.getElementById(id);
const bundle = JSON.parse($("bundle").textContent);
$("bundle").remove();
const spec = bundle.spec,
  zh = spec.language === "zh";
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
const paths = {
  moon: "M20.5 13.5A9 9 0 0 1 10.5 3a9 9 0 1 0 10 10.5Z",
  sun: "M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0ZM12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5",
  sliders:
    "M3 7h4m5 0h9M3 17h9m5 0h4M12 7a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0Zm5 10a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0Z",
  eye: "M2 12q10-16 20 0-10 16-20 0ZM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0Z",
  reset: "M3 11a9 9 0 1 1 2.5 7M3 4v7h7",
  right: "M4 12h16m-7-7 7 7-7 7",
  shield: "m12 2 8.5 3v6c0 5-3 8.5-8.5 11-5.5-2.5-8.5-6-8.5-11V5ZM8.5 11.8l2.5 2.5 4.8-5",
  plus: "M5 12h14M12 5v14",
  minus: "M5 12h14",
  down: "m6 9 6 6 6-6",
  copy: "M10 9h9a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-9a2 2 0 0 1-2-2v-9a2 2 0 0 1 2-2ZM15 6V4a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h1",
  expand: "M9 3H3v6m12-6h6v6M3 15v6h6m12-6v6h-6",
  shrink: "M3 9h6V3m6 0v6h6M3 15h6v6m6 0v-6h6",
  upload: "M4 15v4a1.5 1.5 0 0 0 1.5 1.5h13A1.5 1.5 0 0 0 20 19v-4M12 15V3M7 8l5-5 5 5",
  swap: "M4 8h16l-4-4M20 16H4l4 4",
  download: "M3 15v4a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-4M12 3v12m-5-5 5 5 5-5",
  terminal: "m4 5 7 7-7 7m9-1h7",
  info: "M22 12A10 10 0 1 1 2 12a10 10 0 1 1 20 0ZM12 16v-5m0-3v-.2",
  file: "M5 2h9l5 5v15H5zM14 2v6h5m-10 5h6m-6 4h5",
  check: "m5 12 4.5 4.5L19 7",
  close: "M6 6l12 12M6 18 18 6",
  success: "M22 12A10 10 0 1 1 2 12a10 10 0 1 1 20 0ZM8 12l3 3 5-6",
  stop: "M5 5h14v14H5z",
  code: "m7 7-5 5 5 5m10-10 5 5-5 5m-4-14-4 18",
  zip: "M5 2h9l5 5v15H5zM10 2v2h2V2m-2 5h2V6h-2zm0 3h2v1h-2zm0 4h2v4h-2z",
  folder: "M3 5h7l2 3h9v12H3zM8 14h8",
};

function el(tag, cls, text) {
  const item = document.createElement(tag);
  if (cls) item.className = cls;
  if (text != null) item.textContent = text;
  return item;
}
function icon(name, size = 18) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  const path = document.createElementNS(ns, "path");
  const attrs = {
    width: size,
    height: size,
    viewBox: "0 0 24 24",
    stroke: "currentColor",
    "stroke-linecap": "round",
    "stroke-linejoin": "round",
    fill: "none",
    "stroke-width": 1.8,
    "aria-hidden": "true",
  };
  for (const [k, v] of Object.entries(attrs)) svg.setAttribute(k, v);
  path.setAttribute("d", paths[name]);
  svg.append(path);
  return svg;
}
function tooltip(button, name, description) {
  button.replaceChildren(icon(name));
  button.title = description;
  button.setAttribute("aria-label", description);
  return button;
}
function button(text, action, cls) {
  const btn = el("button", cls, text);
  btn.type = "button";
  btn.onclick = action;
  return btn;
}
function byteSize(n) {
  return n < 1024
    ? n + " B"
    : n < 1048576
      ? (n / 1024).toFixed(1) + " KB"
      : (n / 1048576).toFixed(1) + " MB";
}
function decode(text) {
  return Uint8Array.fromBase64
    ? Uint8Array.fromBase64(text)
    : Uint8Array.from(atob(text), (c) => c.charCodeAt(0));
}
const ext = (name) => (name.includes(".") ? name.split(".").pop().toLowerCase() : "");
const encoder = new TextEncoder(),
  decoder = new TextDecoder();
const controls = new Map(),
  files = new Map();
const limit = 16 * 1024 * 1024;
const fileFields = spec.fields.filter((f) => f.kind === "file");
let job,
  timer,
  urls = [],
  current,
  raw = false;
let isDark = matchMedia("(prefers-color-scheme:dark)").matches;

function theme() {
  document.documentElement.classList.toggle("dark", isDark);
  tooltip(
    $("theme"),
    isDark ? "sun" : "moon",
    isDark ? t("Light theme", "浅色模式") : t("Dark theme", "深色模式"),
  );
}
function modal(title, ...nodes) {
  $("dialogtitle").textContent = title;
  $("content").replaceChildren(...nodes);
  $("dialog").showModal();
}
function dialogAbout() {
  const list = [
    "Pyodide " + spec.pyodide,
    "Python " + spec.python,
    ...spec.packages.map((w) => w.name + " " + w.version + "\n" + w.url + "\nSHA-256 " + w.sha256),
  ];
  const source = el(
    "pre",
    null,
    list.join("\n\n") + "\n\nhttps://github.com/pyodide/pyodide/tree/" + spec.pyodide,
  );
  const licenses = Object.entries(bundle.notices).map(([label, text]) => {
    const d = el("details");
    d.append(el("summary", null, label), el("pre", null, text));
    return d;
  });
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
    file.bytes.length < 400000 &&
    /^(txt|vtt|srt|ass|csv|tsv|sql|md|py|js|html|css|json|xml|yaml|toml|log)$/i.test(ext(file.name))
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
  const edit = button(t("Edit text", "编辑文本"), () => editFile(f));
  const remove = button(t("Remove", "移除"), () => {
    fileRevision++;
    files.delete(f);
    paint();
    dirty();
  });
  const actions = el("div", "editrow");
  actions.append(edit, remove);
  function paint() {
    const file = files.get(f),
      meta = el("span", "meta");
    const help = file
      ? (file.sample ? labels.sample + " · " : "") + byteSize(file.bytes.length)
      : (f.accept ? f.accept.toUpperCase() + " · " : "") + t("Up to 16 MB", "最大 16 MB");
    const name = file ? file.name : t("Choose or drop a file", "点击选择或拖入文件");
    meta.append(el("strong", null, name), el("span", null, help));
    drop.replaceChildren(file ? fileBadge(name) : icon("upload", 26), meta);
    if (file) drop.append(icon("swap", 20));
    drop.title = file ? t("Replace file", "替换文件") : name;
    drop.setAttribute("aria-label", drop.title + " · " + name);
    edit.hidden = !canEdit(file);
    remove.hidden = !file;
  }
  async function select(file) {
    if (!file) return;
    const revision = ++fileRevision;
    files.delete(f);
    paint();
    dirty();
    try {
      if (file.size > limit) throw Error(t("Choose a file under 16 MB.", "请选择小于 16 MB 的文件。"));
      if (!file.size)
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
      const bytes = new Uint8Array(await file.arrayBuffer());
      if (revision !== fileRevision || !picker.isConnected) return;
      files.set(f, { name: file.name, bytes });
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
function addControl(f, index) {
  if (["literal", "output"].includes(f.kind)) return;
  const wrap = el("div", "field"),
    label = el("label", null, f.label);
  const place = f.advanced ? $("extra") : $("fields");
  place.append(wrap);
  if (f.advanced) $("advanced").hidden = false;
  if (f.kind === "file") {
    const single = fileFields.length === 1;
    const row = el("div", "row filelabel");
    row.append(el("span", "label", single && !f.customLabel ? t("Source file", "源文件") : f.label));
    wrap.append(row);
    if (f.sample)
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
  input.id = id;
  input.autocomplete = "off";
  input.spellcheck = false;
  label.htmlFor = id;
  if (kind === "stdin") label.textContent = t("Input text", "输入文本");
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
      if (!f.value) input.add(new Option(t("Choose…", "请选择…"), ""));
      for (const value of f.choices) {
        const fmt = value.length <= 5 && /format/i.test(f.label) ? value.toUpperCase() : value;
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
      if (f.unit) label.append(document.createTextNode(" (" + f.unit + ")"));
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
    input.value = f.value;
  }
  if (f.help) {
    const help = el("small", null, f.help);
    help.id = id + "-help";
    input.setAttribute("aria-describedby", help.id);
    wrap.append(help);
  }
  input.addEventListener("input", dirty);
  controls.set(f, input);
}

function invocation(validate = false) {
  const argv = [spec.entry.command],
    inputs = [];
  let stdin = "";
  for (const f of spec.fields) {
    const field = controls.get(f);
    if (f.kind === "stdin") {
      stdin = field.value;
      continue;
    }
    if (f.kind === "bool") {
      if (field.checked) argv.push(f.flag);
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
        f.path || (file ? file.name.replace(/^[-.]+/, "_").replace(/[^\p{L}\d._ -]/gu, "_") : "<file>");
      if (file) {
        if (validate && inputs.some((x) => x.path === value))
          throw Error(t("Use different filenames.", "请使用不同的文件名。"));
        inputs.push({ path: value, bytes: file.bytes });
      }
    } else if (field) {
      value = field.value;
      if (!value && !f.required) continue;
      if (f.unit) value += f.unit;
    }
    if (f.join) argv.push(f.flag + "=" + value);
    else {
      if (f.flag) argv.push(f.flag);
      argv.push(value);
    }
  }
  return { config: { argv, stdin, entry: spec.entry, stdout: spec.stdout }, inputs };
}
function showCommand() {
  const cmd = invocation().config.argv;
  const quote = (s) => (/^[a-zA-Z0-9_.=:@/+-]+$/.test(s) ? s : "'" + s.replaceAll("'", "'\\''") + "'");
  $("command").textContent = (spec.sources.length ? "python " : "") + cmd.map(quote).join(" ");
}
