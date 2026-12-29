// Tasks in one app share immutable code and compatible input slots. A toolbox
// switches whole apps instead (including the package set and Python environment).
const tasks = spec.tasks || [];
const drafts = new Map();
let activeTask = 0;
const slot = (f) => f.share ?? f;
const visibleField = (f) => !f.fixed && !["literal", "output"].includes(f.kind);
const valueOf = (f) => {
  const control = controls.get(f);
  if (f.kind === "file") return files.get(f);
  return f.kind === "bool" ? control.checked : control.value;
};
function switchTask(index) {
  if (activeTask === index) return;
  for (const f of controls.keys()) if (f.kind !== "folder") drafts.set(slot(f), valueOf(f));
  const task = tasks[index];
  activeTask = index;
  Object.assign(spec, { fields: task.fields, entry: task.entry, stdout: task.stdout });
  fileFields = spec.fields.filter((f) => f.kind === "file");
  clearResult();
  reset(true);
  updateTabs();
  warm();
  $("live").textContent = task.title;
}
function updateTabs() {
  const task = tasks[activeTask];
  $("task-picker").selectedIndex = activeTask;
  for (const [index, tab] of Array.from($("tabs").children).entries()) {
    tab.setAttribute("aria-selected", String(index === activeTask));
    tab.tabIndex = index === activeTask ? 0 : -1;
  }
  $("workspace").setAttribute("aria-labelledby", task.id);
  $("task-note").textContent = task.description;
}
function setupTasks() {
  if (!tasks.length) return;
  const nav = $("tasks"),
    tabs = $("tabs"),
    picker = $("task-picker");
  // Use the canonical task fields as Map keys, including on the first visit.
  spec.fields = tasks[0].fields;
  fileFields = spec.fields.filter((f) => f.kind === "file");
  nav.hidden = false;
  $("workspace").setAttribute("role", "tabpanel");
  const heading = t("Choose task", "选择任务");
  tabs.setAttribute("aria-label", heading);
  picker.setAttribute("aria-label", heading);
  picker.after(icon("down", 18));
  tasks.forEach((task, i) => {
    picker.add(new Option(task.title, String(i)));
    const tab = button(task.title, () => switchTask(i));
    tab.id = task.id;
    tab.setAttribute("role", "tab");
    tab.setAttribute("aria-controls", "workspace");
    if (task.icon) tab.prepend(icon(task.icon, 18));
    tabs.append(tab);
  });
  tabs.onkeydown = (event) => {
    const index = {
      ArrowLeft: activeTask - 1,
      ArrowRight: activeTask + 1,
      Home: 0,
      End: tasks.length - 1,
    }[event.key];
    if (index === undefined) return;
    event.preventDefault();
    switchTask((index + tasks.length) % tasks.length);
    tabs.children[activeTask].focus();
  };
  picker.onchange = () => switchTask(picker.selectedIndex);
  updateTabs();
  // Pick a native menu when the actual translated labels won't fit.
  function fit() {
    nav.classList.toggle("compact", tasks.length > 5 || tabs.scrollWidth > nav.clientWidth);
  }
  new ResizeObserver(fit).observe(nav);
  document.fonts.ready.then(fit);
  fit();
}

function drawFields(restore) {
  $("find-options").value = "";
  const sorted = spec.fields
    .filter(visibleField)
    .sort((a, b) => (a.priority ?? 1) - (b.priority ?? 1));
  const grouped = new Map();
  const advanced = sorted.filter((f) => f.advanced);
  const accordion = advanced.length >= 6 && new Set(advanced.map((f) => f.group)).size > 1;
  const counts = new Map();
  for (const f of sorted) {
    const id = String(!!f.advanced) + ":" + f.group;
    counts.set(id, (counts.get(id) || 0) + 1);
  }
  $("extra").classList.toggle("many", advanced.length >= 6);
  for (const [i, f] of sorted.entries()) {
    const area = f.advanced ? $("extra") : $("fields");
    let parent = area;
    const fold = f.advanced && accordion;
    const group = f.group || (fold ? t("Other options", "其他选项") : "");
    if (
      group &&
      (counts.get(String(!!f.advanced) + ":" + group) > 1 || (f.advanced && advanced.length > 2))
    ) {
      const key = area.id + ":" + group;
      if (!grouped.has(key)) {
        const set = el("fieldset", "field-group");
        set.append(el("legend", fold ? "sr" : null, group));
        grouped.set(key, set);
        if (fold) {
          const section = el("details", "option-section");
          const summary = el("summary", null, group);
          summary.append(icon("down", 16));
          section.append(summary, set);
          area.append(section);
        } else area.append(set);
      }
      parent = grouped.get(key);
    }
    addControl(f, i, parent);
    const control = controls.get(f);
    if (!restore) drafts.delete(slot(f));
    if (!drafts.has(slot(f))) continue;
    const value = drafts.get(slot(f));
    if (f.kind === "file") {
      if (value) files.set(f, value);
      else files.delete(f);
      control.paint();
    } else if (f.kind === "bool") control.checked = value;
    else {
      control.value = value;
      if (f.kind === "color" || f.suggest === "separator") control.oninput();
    }
  }
}
// Keep arbitrary column names editable even for non-standard CSV dialects.
function suggestNames(fields) {
  const columns = fields.filter((f) => ["columns", "properties"].includes(f.suggest));
  if (!columns.length) return;
  const file = files.values().next().value;
  let choices = [];
  if (file && files.size === 1 && ["csv", "tsv"].includes(ext(file.name))) {
    const header = decoder.decode(file.bytes.subarray(0, 8192)).split(/\r?\n/, 1)[0];
    const table = tablePreview(header, ext(file.name));
    if (table)
      choices = Array.from(table.querySelectorAll("th"))
        .slice(1)
        .map((cell) => cell.textContent);
  }
  let properties = [];
  if (file && files.size === 1 && ext(file.name) === "json" && file.bytes.length <= 512000) {
    try {
      const value = JSON.parse(decoder.decode(file.bytes));
      if (value && typeof value === "object" && !Array.isArray(value))
        properties = Object.keys(value)
          .filter((key) => key.length <= 100 && /^[\p{L}_$][\p{L}\p{N}_$-]*$/u.test(key))
          .slice(0, 100);
    } catch {
      // Incomplete JSON during editing. Keep user-entered values.
    }
  }
  for (const f of columns) {
    const list = controls.get(f).list;
    const names = f.suggest === "properties" ? properties : choices;
    list.replaceChildren(...names.filter(Boolean).map((v) => new Option(v, v)));
  }
}
function syncFields(changed) {
  const fields = [...controls.keys()];
  if (!changed) suggestNames(fields);
  const byKey = new Map(fields.map((f) => [f.key, f]));
  if (changed?.exclusive && changed.kind === "bool" && valueOf(changed)) {
    for (const f of fields) {
      if (f !== changed && f.exclusive === changed.exclusive && f.kind === "bool")
        controls.get(f).checked = false;
    }
  }
  for (const f of fields) {
    if (!f.when) continue;
    const hidden = Object.entries(f.when).some(([key, expected]) => {
      const actual = String(valueOf(byKey.get(key)));
      return Array.isArray(expected) ? !expected.includes(actual) : actual !== String(expected);
    });
    const box = fieldBox(f);
    box.hidden = hidden;
    for (const input of box.querySelectorAll("input,select,textarea,button"))
      input.disabled = hidden;
  }
  for (const set of $("form").querySelectorAll("fieldset"))
    set.hidden = !set.querySelector(".field:not([hidden])");
  const count = $("extra").querySelectorAll(".field:not([hidden])").length;
  $("advanced").hidden = !count;
  $("find-options").hidden = count < 6;
  filterOptions();
}
function fieldBox(f) {
  const control = controls.get(f);
  return (f.kind === "file" ? control.drop : control).closest(".field");
}
function validateGroups() {
  const groups = new Map();
  for (const f of controls.keys()) {
    if (!f.exclusive || fieldBox(f).hidden) continue;
    if (!groups.has(f.exclusive)) groups.set(f.exclusive, []);
    groups.get(f.exclusive).push(f);
  }
  for (const group of groups.values()) {
    const selected = group.filter((f) => valueOf(f));
    if (selected.length > 1 || (!selected.length && group[0].mustChoose)) {
      if (group.some((f) => f.advanced)) $("advanced").open = true;
      throw Error(t("Choose one of ", "请选择其中一项 ") + group.map((f) => f.label).join(" / "));
    }
  }
}

const finder = $("find-options");
finder.placeholder = t("Search options…", "搜索设置…");
finder.setAttribute("aria-label", finder.placeholder);
$("not-found").textContent = t("No matching options.", "没有匹配的设置。");
finder.oninput = filterOptions;
function filterOptions() {
  const query = finder.hidden ? "" : finder.value.trim().toLowerCase();
  for (const f of controls.keys()) {
    if (!f.advanced) continue;
    const label = [f.key, f.label, f.help, f.group, f.longFlag].join(" ").toLowerCase();
    // Filtering is visual only. Validation and argv remain unchanged.
    fieldBox(f).classList.toggle("filtered", Boolean(query && !label.includes(query)));
  }
  for (const set of $("extra").querySelectorAll("fieldset"))
    set.classList.toggle("filtered", !set.querySelector(".field:not([hidden],.filtered)"));
  for (const section of $("extra").querySelectorAll(".option-section")) {
    section.hidden = !section.querySelector(".field:not([hidden],.filtered)");
    if (query && section.dataset.previous === undefined)
      section.dataset.previous = String(section.open);
    if (query) section.open = true;
    else if (section.dataset.previous !== undefined) {
      section.open = section.dataset.previous === "true";
      delete section.dataset.previous;
    }
  }
  $("not-found").hidden = !query || !!$("extra").querySelector(".field:not([hidden],.filtered)");
}
