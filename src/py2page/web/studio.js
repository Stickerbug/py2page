// A command is an ordered list of typed parts. Shell text is only a copy format.
const spec = JSON.parse($("bundle").textContent);
$("bundle").remove();
const native = spec.mode === "native",
  zh = spec.language === "zh";
const t = (en, cn) => (zh ? cn : en);
const tasks = structuredClone(spec.tasks);
let active = 0,
  catalog,
  options,
  busy = false,
  sessionEnded = false,
  url = null;
const controls = new Map(),
  disclosures = new Set();
const task = () => tasks[active];
const flags = () => task().parts.filter((p) => p.flag);
const selected = (flag) => flags().some((p) => p.flag === flag && p.on);
const enabled = (opt) => !opt.requires || opt.requires.some(selected);
const enabledParts = () => flags().filter((p) => p.on && enabled(options.get(p.flag)));
const copyLabel = t("Copy command", "复制命令");
const setLabel = (id, name, label) => $(id).replaceChildren(icon(name, 18), label);
const alertText = (msg) => {
  $("message").hidden = !msg;
  $("message").textContent = msg || "";
};
Object.assign(paths, {
  video: "M3 5h12v14H3zM15 10l6-4v12l-6-4",
  audio: "M3 10v4M7 6v12M12 3v18M17 6v12M21 10v4",
  captions: "M3 5h18v14H3zM6 11h4m3 0h5M6 15h7m3 0h2",
  list: "M3 6h1m4 0h13M3 12h1m4 0h13M3 18h1m4 0h13",
  search: "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0Zm-2 5 6 6",
  globe: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM2 12h20M12 2q-8 10 0 20 8-10 0-20",
  art: "M3 4h18v16H3zM3 17l6-6 5 5 3-3 4 4M15 8h.5",
  tuning: "M5 3v18M12 3v18M19 3v18M2 9h6M9 15h6M16 7h6",
});
function initialize() {
  document.documentElement.lang = spec.language;
  document.title = spec.title + " · " + spec.brand;
  $("brand").textContent = spec.brand;
  $("title").textContent =
    spec.title + (native ? t(" downloader", " 下载工具") : t(" command builder", " 命令生成器"));
  $("version").textContent = [spec.title, spec.version].join(" ");
  $("subtitle").textContent = native
    ? t(
        "Paste a YouTube link or use the local sample. Files are saved on this computer.",
        "粘贴 YouTube 视频链接，或使用本机样片。文件保存在这台电脑上。",
      )
    : t(
        "Build a command offline, then copy it to your terminal. This page does not run the command.",
        "离线生成命令，复制到终端运行。",
      );
  setLabel(
    "mode",
    native ? "terminal" : "shield",
    native ? t("Native", "本机运行") : t("Offline", "离线编辑"),
  );
  setLabel("optionsTitle", "sliders", t("Settings", "参数设置"));
  setLabel("reset", "reset", t("Reset", "重置"));
  setLabel("jump", "plus", t("Options", "添加参数"));
  setLabel(
    "cmd-label",
    "terminal",
    native ? t("Copyable command", "复制用命令") : t("Command", "命令"),
  );
  setLabel("copy", "copy", copyLabel);
  setLabel("start", "right", t("Run", "开始运行"));
  setLabel("cancel", "stop", t("Cancel", "取消"));
  setLabel("about", "info", t("About this page", "关于此页"));
  $("query").before(icon("search"));
  $("query").placeholder = t("Search by name, flag or description", "搜索参数名、简写或说明");
  $("query").setAttribute("aria-label", $("query").placeholder);
  $("tabs").setAttribute("aria-label", t("Tasks", "任务"));
  $("tasks").hidden = tasks.length < 2;
  $("query").oninput = () => {
    $("groups").scrollTop = 0;
    drawLibrary();
  };
  $("scope").onclick = () => {
    $("scope").setAttribute(
      "aria-pressed",
      String($("scope").getAttribute("aria-pressed") !== "true"),
    );
    $("groups").scrollTop = 0;
    drawLibrary();
  };
  $("scope").hidden = !native;
  $("scope").setAttribute("aria-pressed", String(native));
  $("theme").onclick = () => {
    isDark = !isDark;
    theme();
  };
  $("jump").onclick = () => {
    $("query").focus();
  };
  $("shell").onchange = sync;
  $("copy").onclick = copyCommand;
  $("editor").onsubmit = (e) => {
    e.preventDefault();
    if (!native) copyCommand();
  };
  $("reset").onclick = () => {
    if (busy) return;
    tasks[active] = structuredClone(spec.tasks[active]);
    url = null;
    choose(active);
  };
  $("about").onclick = () => {
    $("dialogtitle").textContent = spec.title + " " + spec.version;
    const body = el(
      "p",
      null,
      native
        ? t(
            "Native execution is limited to reviewed options and one YouTube video. Local runs use a fresh folder and disable plugins, user configuration and playlists. Other options are available for manual commands only.",
            "本机运行仅支持经过校验的参数和单个 YouTube 视频，使用独立目录并禁用插件、用户配置与播放列表。其他参数仅用于手动生成命令。",
          )
        : spec.inspection
          ? t(
              "Generated from saved help. Check the syntax and defaults against your installed version before use.",
              "根据保存的帮助文本生成。请对照本机版本检查命令语法和默认值。",
            )
          : t(
              "Inspect generated commands before running them. The catalog is read from source and may miss dynamic options. Sensitive fields are masked in command text.",
              "执行前请检查命令。选项目录从源码读取，可能缺少动态参数。敏感值会在命令中隐藏。",
            ),
    );
    $("content").replaceChildren(body);
    if (spec.inspection?.ambiguous.length) {
      $("content").append(
        el(
          "p",
          null,
          t("Check conflicting declarations for ", "请核对有冲突的选项 ") +
            spec.inspection.ambiguous.join(", "),
        ),
      );
    }
    if (spec.package)
      $("content").append(el("pre", null, spec.package.url + "\nSHA-256 " + spec.package.sha256));
    for (const [name, license] of Object.entries(spec.notices || {})) {
      const notice = el("details");
      notice.append(el("summary", null, name), el("pre", null, license));
      $("content").append(notice);
    }
    $("dialog").showModal();
  };
  tooltip($("close"), "close", t("Close", "关闭")).onclick = () => $("dialog").close();
  theme();
  tasks.forEach((item, i) => {
    const tab = button(item.title, () => choose(i));
    tab.setAttribute("role", "tab");
    if (item.icon) tab.prepend(icon(item.icon));
    tab.onkeydown = (e) => {
      const dest = {
        ArrowRight: (i + 1) % tasks.length,
        ArrowLeft: (i + tasks.length - 1) % tasks.length,
        Home: 0,
        End: tasks.length - 1,
      }[e.key];
      if (dest !== undefined && !busy) {
        e.preventDefault();
        choose(dest);
        $("tabs").children[dest].focus();
      }
    };
    $("tabs").append(tab);
  });
  choose(0);
}
function choose(index) {
  if (busy) return;
  active = index;
  catalog = task().options || spec.options;
  options = new Map(catalog.map((o) => [o.flag, o]));
  for (const p of flags()) {
    p.on ??= true;
    if (native && !spec.ffmpeg && p.flag === "--format" && !p.changed) p.values[0] = "best";
  }
  for (const [i, tab] of [...$("tabs").children].entries()) {
    tab.setAttribute("aria-selected", String(i === index));
    tab.tabIndex = i === index ? 0 : -1;
  }
  $("query").value = "";
  $("groups").scrollTop = 0;
  $("outcome").hidden = true;
  drawForm();
  drawLibrary();
}
function drawLibrary() {
  const query = $("query").value.trim().toLowerCase(),
    scope = native && $("scope").getAttribute("aria-pressed") === "true";
  const groups = new Map();
  let count = 0;
  for (const opt of catalog) {
    if (scope && !opt.native) continue;
    if (
      query &&
      ![...opt.aliases, opt.label, opt.help, opt.group, opt.hint]
        .join(" ")
        .toLowerCase()
        .includes(query)
    )
      continue;
    if (!groups.has(opt.group)) groups.set(opt.group, []);
    groups.get(opt.group).push(opt);
    count++;
  }
  setLabel("libraryTitle", "list", t("Options", "选项库"));
  $("libraryTitle").append(
    el("span", "chip", query || scope ? count + " / " + catalog.length : count),
  );
  $("scope").textContent = t("Runnable only", "仅显示可运行");
  $("groups").replaceChildren();
  for (const [name, group] of groups) {
    const section = el("details"),
      summary = el("summary");
    const glyph =
      [
        "video",
        "captions",
        "tuning",
        "download",
        "filter",
        "art",
        "folder",
        "terminal",
        "globe",
        "sliders",
        "shield",
        "code",
        "stop",
        "file",
        "globe",
        "info",
      ][group[0].rank] || "sliders";
    summary.append(icon(glyph), name, el("span", null, group.length), icon("down", 16));
    section.append(summary);
    function populate() {
      if (section.childElementCount === 1) for (const opt of group) section.append(choice(opt));
    }
    section.open = !!query || disclosures.has(name);
    if (section.open) populate();
    section.ontoggle = () => {
      if (section.open) populate();
      if (!query) section.open ? disclosures.add(name) : disclosures.delete(name);
    };
    $("groups").append(section);
  }
  if (!count) {
    const tip = el("p", "muted", t("No matching options.", "没有匹配的参数。"));
    if (scope)
      tip.append(button(t("Search all", "搜索全部参数"), () => $("scope").click(), "quiet"));
    $("groups").append(tip);
  }
}
function choice(opt) {
  const row = el("div", "choice"),
    desc = el("div"),
    current = flags().filter((p) => p.flag === opt.flag);
  const add = button("", () => toggle(opt), "icon");
  add.disabled = busy;
  add.dataset.flag = opt.flag;
  const present = current.length > 0;
  const remove = present && !opt.multiple;
  add.classList.toggle("on", present);
  tooltip(
    add,
    remove ? "check" : "plus",
    (remove ? t("Remove ", "移除 ") : t("Add ", "添加 ")) + opt.flag,
  );
  add.setAttribute("aria-pressed", String(present));
  desc.append(el("code", null, opt.aliases.join(", ")));
  if (opt.label !== opt.flag && zh && /[\u4e00-\u9fff]/.test(opt.label))
    desc.prepend(el("p", "label", opt.label));
  if (opt.help) desc.append(el("p", "muted", opt.help));
  const notes = [];
  if (opt.multiple) notes.push(t("Repeatable", "可重复添加"));
  if (native && !opt.native) notes.push(t("Command only", "仅生成命令"));
  if (opt.arity > 1) notes.push(opt.arity + t(" values", " 个值"));
  if (notes.length) desc.append(el("p", "flag-note", notes.join(" · ")));
  row.append(desc, add);
  return row;
}
function toggle(opt) {
  if (busy) return;
  const found = flags().find((p) => p.flag === opt.flag);
  if (found && !opt.multiple) {
    removePart(found);
    return;
  }
  if (opt.requires && !enabled(opt)) {
    const parent = flags().find((p) => opt.requires.includes(p.flag));
    if (parent) parent.on = true;
    else {
      const prerequisite = opt.requires.map((f) => options.get(f)).find(Boolean);
      if (prerequisite) insert(prerequisite);
    }
  }
  const part = insert(opt);
  drawForm();
  drawLibrary();
  controls.get(part)?.querySelector("input, select")?.focus();
}
function insert(opt) {
  if (opt.exclusive)
    task().parts = task().parts.filter(
      (p) => !p.flag || options.get(p.flag).exclusive !== opt.exclusive,
    );
  const values = Array.from(
    { length: opt.arity },
    () => opt.choices?.[0] ?? opt.suggestions?.[0] ?? "",
  );
  const part = { flag: opt.flag, spelling: opt.flag, on: true, values, join: opt.join ?? null };
  const slot = task().parts.findIndex((p) => p.literal === "--" || "value" in p);
  task().parts.splice(slot < 0 ? task().parts.length : slot, 0, part);
  return part;
}
function removePart(part) {
  if (busy) return;
  task().parts = task().parts.filter((p) => p !== part);
  drawForm();
  drawLibrary();
}
function drawForm() {
  controls.clear();
  $("inputs").replaceChildren();
  $("selected").replaceChildren();
  let number = 0,
    position = 0;
  for (const part of task().parts) {
    if ("literal" in part) continue;
    const box = el("div", "field"),
      line = el("div", "row"),
      label = el("label");
    const id = "option-" + number++;
    controls.set(part, box);
    line.append(label);
    box.append(line);
    label.htmlFor = id;
    if (!part.flag) {
      const input = el("input");
      if (spec.inspection) {
        part.label = t("Argument ", "输入 ") + ++position;
        line.append(
          tooltip(
            button("", () => removePart(part), "icon"),
            "close",
            t("Remove ", "移除 ") + part.label,
          ),
        );
      }
      label.textContent = part.label;
      input.id = id;
      input.name = part.url ? "url" : part.label;
      input.spellcheck = false;
      input.value = part.sharedUrl ? (url ?? part.value) : part.value;
      if (part.url) {
        input.type = "url";
        input.placeholder = "https://www.youtube.com/watch?v=…";
        if (native)
          line.append(
            button(
              t("Use sample", "使用样片"),
              () => {
                if (busy) return;
                input.value = location.origin + "/sample.html";
                const fmt = flags().find((p) => p.flag === "--format");
                if (fmt) {
                  fmt.values[0] = "best";
                  fmt.changed = true;
                }
                input.oninput();
                drawForm();
              },
              "quiet",
            ),
          );
      }
      input.oninput = () => {
        if (part.sharedUrl) url = input.value;
        else part.value = input.value;
        sync();
      };
      box.append(input);
      $("inputs").append(box);
      continue;
    }
    const opt = options.get(part.flag);
    label.textContent = opt.label;
    label.title = [...opt.aliases, opt.help].join("  ");
    if (opt.specifier) label.textContent = part.spelling;
    const remove = tooltip(
      button("", () => removePart(part), "icon"),
      "close",
      t("Remove ", "移除 ") + part.flag,
    );
    line.append(remove);
    if (!part.values.length) {
      const input = el("input");
      input.id = id;
      input.type = "checkbox";
      input.name = opt.flag;
      input.checked = part.on;
      input.onchange = () => {
        part.on = input.checked;
        sync();
      };
      label.className = "check";
      label.prepend(input);
    } else {
      for (let i = 0; i < part.values.length; i++) addValue(part, opt, i, id, box);
    }
    $("selected").append(box);
  }
  if (spec.inspection) {
    const add = button(
      t("Add argument", "添加位置参数"),
      () => {
        const part = { value: "" };
        task().parts.push(part);
        drawForm();
        controls.get(part).querySelector("input").focus();
      },
      "quiet",
    );
    add.id = "add-argument";
    add.prepend(icon("plus", 16));
    $("inputs").append(add);
  } else if (!controls.size)
    $("inputs").append(
      el("p", "muted", t("Choose an option from the catalog.", "从选项库添加参数。")),
    );
  sync();
}
function addValue(part, opt, i, id, box) {
  const choices = opt.choices || opt.suggestions,
    value = part.values[i];
  const menu = choices && !part.custom && choices.includes(value);
  const input = el(menu ? "select" : "input");
  input.id = id + (i ? "-" + i : "");
  input.name = opt.flag;
  input.spellcheck = false;
  if (i) input.setAttribute("aria-label", opt.label + " " + (i + 1));
  if (menu) {
    for (const v of choices) input.add(new Option(opt.names?.[v] || v, v));
    if (!opt.choices) input.add(new Option(t("Custom…", "自定义…"), ""));
    const wrapper = el("div", "select");
    wrapper.append(input, icon("down"));
    box.append(wrapper);
  } else {
    input.type = opt.sensitive ? "password" : opt.numeric ? "number" : "text";
    if (opt.numeric) input.step = opt.numeric === "int" ? 1 : "any";
    input.placeholder = [opt.hint || opt.flag, opt.arity > 1 ? String(i + 1) : ""].join(" ").trim();
    if (part.redacted) {
      input.placeholder = t("Value omitted from example", "示例值已省略");
      input.readOnly = true;
    }
    input.autocomplete = opt.sensitive ? "new-password" : "off";
    box.append(input);
  }
  input.value = value;
  input.oninput = () => {
    if (menu && !opt.choices && input.value === "") {
      part.custom = true;
      part.values[i] = "";
      drawForm();
      controls.get(part).querySelector("input").focus();
      return;
    }
    part.values[i] = input.value;
    part.changed = true;
    sync();
  };
}
