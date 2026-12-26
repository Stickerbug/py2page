let standby, expiry;
function dispose(worker) {
  worker.terminate();
  URL.revokeObjectURL(worker.sourceURL);
}
function prepareWorker() {
  const url = URL.createObjectURL(new Blob([bundle.worker], { type: "text/javascript" }));
  const worker = new Worker(url);
  worker.sourceURL = url;
  worker.postMessage({ assets: bundle.assets });
  return worker;
}
function warm() {
  if (job || standby || document.hidden) return;
  try {
    standby = prepareWorker();
    const discard = () => {
      if (standby) dispose(standby);
      standby = null;
    };
    standby.onerror = discard;
    expiry = setTimeout(discard, 90000);
  } catch {
    // Running on demand will show the actual platform error.
  }
}
function busy(value) {
  $("run").disabled = value;
  $("run").replaceChildren(
    value ? el("span", "spin") : labels.run,
    value ? t("Preparing…", "正在准备…") : icon("right", 19),
  );
  $("cancel").hidden = !value;
  $("preview").setAttribute("aria-busy", String(value));
}
function stop() {
  clearTimeout(timer);
  if (job) dispose(job);
  job = null;
  busy(false);
}
function hasImageResult() {
  return !fileFields.length && currentResult?.files.length === 1 && $("canvas").querySelector("img");
}
function markPrevious(note) {
  $("save").hidden = true;
  $("save").removeAttribute("href");
  $("previewTitle").textContent = t("Previous result", "上次结果");
  metadata(current.file.name, note, "file");
  $("log").textContent = "";
}
function dirty(event) {
  stop();
  notify();
  // Keep a single image in view while editing, but never offer a stale download.
  if (event?.type === "input" && hasImageResult()) {
    markPrevious(t("Run again to update", "重新运行以更新"));
  } else {
    clearResult();
    showInput();
  }
  showCommand();
}
function reset() {
  raw = false;
  files.clear();
  controls.clear();
  $("advanced").open = false;
  $("fields").replaceChildren();
  $("extra").replaceChildren();
  const order = (f) => (["file", "stdin", "textarea"].includes(f.kind) ? 0 : 1);
  const sorted = [...spec.fields].sort((a, b) => order(a) - order(b));
  sorted.forEach(addControl);
  if (!$("fields").childElementCount && !$("extra").childElementCount) {
    $("fields").append(el("p", "muted", t("No input required.", "无需输入，可直接运行。")));
  }
  dirty();
}
function fail(error, logs = "") {
  stop();
  const text = String(error || labels.error);
  clearResult();
  $("log").textContent = logs + "\n" + text;
  const message = text.trim().split("\n").pop().slice(0, 400);
  notify(message);
  $("status").hidden = true;
  center("info", t("Couldn’t finish", "运行未完成"), labels.error);
}
function run(auto = false) {
  if (job || !$("form").reportValidity()) return;
  let request;
  try {
    request = invocation(true);
  } catch (e) {
    notify(e.message);
    return;
  }
  notify();
  busy(true);
  $("live").textContent = t("Starting…", "启动中…");
  const box = el("div", "center");
  const progress = el("span", "muted", t("Starting the app locally…", "正在本地启动应用…"));
  box.append(el("span", "spin"), progress);
  if (hasImageResult()) {
    markPrevious(t("Updating…", "正在更新…"));
  } else {
    clearResult();
    $("status").hidden = true;
    $("canvas").replaceChildren(box);
  }
  try {
    clearTimeout(expiry);
    const worker = (job = standby || prepareWorker());
    standby = null;
    worker.onmessage = ({ data }) => {
      if (worker !== job) return;
      if (data.phase) {
        progress.textContent = t("Running…", "运行中…");
        $("run").lastChild.textContent = progress.textContent;
        return;
      }
      if (data.error) {
        fail(data.error, data.logs);
        return;
      }
      stop();
      clearResult();
      showOutput({ ...data, auto });
    };
    worker.onerror = (e) => {
      if (worker === job)
        fail(
          e.message ||
            t(
              "Open the saved HTML in a recent version of Chrome or Edge.",
              "请在新版 Chrome 或 Edge 中打开文件。",
            ),
        );
    };
    timer = setTimeout(
      () => fail(t("Time limit reached. Try a smaller file.", "运行超时，请尝试较小的文件。")),
      spec.timeout * 1000,
    );
    worker.postMessage({
      ...request,
      runner: bundle.runner,
      sources: bundle.sources,
      packages: spec.packages,
    });
  } catch (e) {
    fail(e.message);
  }
}

function expand() {
  const full = $("preview").classList.toggle("full");
  tooltip(
    $("expand"),
    full ? "shrink" : "expand",
    full ? t("Restore size", "恢复大小") : t("Expand preview", "放大预览"),
  );
  for (const selector of [".top", ".heading", "#form", "footer"])
    document.querySelector(selector).inert = full;
  $("expand").focus({ preventScroll: true });
}
document.documentElement.lang = spec.language;
document.title = $("title").textContent = spec.title;
$("subtitle").textContent = spec.description;
$("brand").textContent = spec.brand;
$("attribution").textContent =
  spec.packages.length && !spec.sources.length
    ? spec.name + " " + spec.packages[0].version
    : t("About this app", "关于此应用");
for (const item of document.querySelectorAll("[data-label]"))
  item.textContent = labels[item.dataset.label];
for (const item of document.querySelectorAll("[data-icon]"))
  item.append(icon(item.dataset.icon, item.closest("h2") ? 20 : 16));
tooltip($("expand"), "expand", t("Expand preview", "放大预览"));
tooltip($("zip"), "zip", t("Download all as ZIP", "下载 ZIP 压缩包"));
tooltip($("close"), "close", labels.close);
$("about").title = t("Components and licenses", "组件与许可");
$("filelist").setAttribute("aria-label", t("Output files", "输出文件"));
$("theme").onclick = () => {
  isDark = !isDark;
  theme();
};
$("about").onclick = dialogAbout;
$("close").onclick = () => $("dialog").close();
$("reset").onclick = reset;
$("save").onclick = () => {
  const file = current.file.name;
  $("live").textContent = t("Downloading ", "正在下载 ") + file;
  $("save").firstElementChild.replaceChildren(icon("check", 16));
  setTimeout(() => $("save").firstElementChild.replaceChildren(icon("download", 16)), 1500);
};
$("expand").onclick = expand;
document.onkeydown = (e) => {
  if (e.key === "Escape" && $("preview").classList.contains("full")) expand();
};
$("inspect").onclick = () => {
  $("logbox").hidden = !$("logbox").hidden;
  $("inspect").setAttribute("aria-expanded", String(!$("logbox").hidden));
};
$("raw").append(icon("code", 16), labels.raw);
$("raw").onclick = () => {
  raw = !raw;
  showFile(current.file, current.output);
};
$("copy").onclick = async () => {
  const text = decoder.decode(current.file.bytes);
  try {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const area = el("textarea", "sr");
      document.body.append(area);
      area.value = text;
      area.select();
      const ok = document.execCommand("copy");
      area.remove();
      if (!ok) throw Error();
      $("copy").focus();
    }
    tooltip($("copy"), "check", t("Copied", "已复制"));
    $("live").textContent = t("Copied", "已复制");
    setTimeout(() => tooltip($("copy"), "copy", labels.copy), 1400);
  } catch {
    notify(t("Select the text and copy it manually.", "请选中文本后手动复制。"));
  }
};
$("form").addEventListener(
  "invalid",
  (e) => {
    if ($("advanced").contains(e.target)) $("advanced").open = true;
  },
  true,
);
$("form").onsubmit = (e) => {
  e.preventDefault();
  run();
};
$("cancel").onclick = () => {
  dirty();
  $("live").textContent = t("Cancelled", "已取消");
  $("run").focus();
};
theme();
reset();
if (spec.autorun) run(true);
else setTimeout(warm, 100);
$("fields").addEventListener("input", warm);
$("fields").addEventListener("change", warm);
$("fields").addEventListener("drop", warm);
