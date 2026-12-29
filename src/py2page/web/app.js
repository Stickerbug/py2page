let standby, expiry, compiled, scheduled;
const conserve = navigator.deviceMemory <= 2 || navigator.connection?.saveData;
function dispose(worker) {
  worker.terminate();
  worker.frameCleanup?.();
  if (worker.sourceURL) URL.revokeObjectURL(worker.sourceURL);
}
function prepareWorker(deferred = false) {
  const url =
    bundle.worker &&
    URL.createObjectURL(new Blob([bundle.worker], { type: "text/javascript" }));
  const worker = new Worker(url || "worker.js");
  worker.sourceURL = url;
  worker.prepared = false;
  if (!deferred) sendRuntime(worker);
  return worker;
}
function sendRuntime(worker, preload = true) {
  // Dedicated worker messages can carry a Module even from file:// in Chromium.
  // A one-shot listener prevents later application messages from writing the cache.
  const remember = ({ data }) => {
    if (!data?.prepared || (standby !== worker && job?.worker !== worker))
      return;
    if (data.expanded) bundle.assets = data.expanded;
    if (data.compiled) compiled = data.compiled;
    worker.prepared = true;
  };
  worker.addEventListener("message", remember, { once: true });
  worker.addEventListener(
    "messageerror",
    () => worker.removeEventListener("message", remember),
    {
      once: true,
    },
  );
  try {
    // Once a worker returns a compiled engine, avoid cloning the compressed
    // binary into every subsequent worker. Keep the original for fallback.
    const assets =
      compiled && spec.engine
        ? { ...bundle.assets, wasm: undefined }
        : bundle.assets;
    worker.postMessage({
      assets,
      packages: spec.packages,
      libraries: spec.libraries,
      runner: bundle.runner,
      preload,
      cache: !conserve,
      compiled,
    });
  } catch (error) {
    if (!compiled) {
      dispose(worker);
      throw error;
    }
    compiled = null;
    worker.postMessage({
      assets: bundle.assets,
      packages: spec.packages,
      libraries: spec.libraries,
      runner: bundle.runner,
      preload,
      cache: !conserve,
    });
  }
}
function discardStandby() {
  clearTimeout(scheduled);
  clearTimeout(expiry);
  if (standby) dispose(standby);
  standby = null;
}
function warm() {
  if (needsRuntime || job || standby || document.hidden) return;
  if (spec.media && mediaMode !== "sample") return;
  try {
    const worker = (standby = prepareWorker());
    worker.onerror = () => {
      if (standby === worker) discardStandby();
    };
    expiry = setTimeout(discardStandby, 60000);
  } catch {
    // Running on demand will show the actual platform error.
  }
}
function scheduleWarm(delay = 200) {
  clearTimeout(scheduled);
  if (!conserve && !document.hidden) scheduled = setTimeout(warm, delay);
}
document.addEventListener("visibilitychange", () => {
  if (document.hidden) discardStandby();
  else scheduleWarm();
});
window.addEventListener("pagehide", discardStandby);
function busy(value) {
  $("run").disabled = value;
  $("run").replaceChildren(
    value ? el("span", "spin") : tasks[activeTask]?.runLabel || labels.run,
    value ? t("Preparing…", "正在准备…") : icon("right", 19),
  );
  $("cancel").hidden = !value;
  $("preview").setAttribute("aria-busy", String(value));
}
function stop() {
  clearTimeout(timer);
  clearTimeout(scheduled);
  if (job) {
    job.controller.abort();
    if (job.worker) dispose(job.worker);
  }
  job = null;
  busy(false);
}
function hasImageResult() {
  return (
    !spec.fileTool &&
    !fileFields.length &&
    currentResult?.files.length === 1 &&
    $("canvas").querySelector("img")
  );
}
function markPrevious(note) {
  $("save").hidden = true;
  $("save").removeAttribute("href");
  $("previewTitle").textContent = t("Previous result", "上次结果");
  metadata(current.file.name, note, "file");
  $("log").textContent = "";
}
function dirty(event, changed) {
  stop();
  syncFields(changed);
  notify();
  // An audio or quality change should not restart playback of the same source.
  if (spec.media && mediaInputUnchanged()) return;
  // Keep a single image in view while editing, but never offer a stale download.
  if (event?.type === "input" && hasImageResult()) {
    markPrevious(t("Run again to update", "重新运行以更新"));
  } else {
    clearResult();
    showInput();
  }
  showCommand();
}
function reset(restore = false) {
  raw = false;
  files.clear();
  controls.clear();
  $("advanced").open = false;
  $("fields").replaceChildren();
  $("extra").replaceChildren();
  if (spec.media) mediaControls(restore);
  if (typeof resetFolder === "function") resetFolder(restore);
  drawFields(restore);
  if (spec.fileTool) setupFileFields();
  if (
    !spec.media &&
    !$("fields").childElementCount &&
    !$("extra").childElementCount
  ) {
    $("fields").append(
      el("p", "muted", t("No input required.", "无需输入，可直接运行。")),
    );
  }
  dirty();
}
function fail(error, logs = "") {
  stop();
  let text = String(error || labels.error);
  let code;
  if (spec.media) {
    code = text.match(/^Error: media:(.*)$/)?.[1];
    if (code || text.startsWith("Error:") || text.includes("Traceback"))
      text = mediaMessage(code);
    logs = "";
  }
  clearResult();
  $("log").textContent = logs + "\n" + text;
  const message = text.trim().split("\n").pop().slice(0, 400);
  notify(message);
  $("status").hidden = true;
  center("info", t("Couldn’t finish", "运行未完成"), labels.error);
  if (spec.media) mediaRecovery(code);
}
async function run(auto = false) {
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
  const progress = el(
    "span",
    "muted",
    needsRuntime
      ? t("Loading Python from jsDelivr…", "正在从 jsDelivr 加载 Python…")
      : t("Starting the app locally…", "正在本地启动应用…"),
  );
  box.append(el("span", "spin"), progress);
  if (hasImageResult()) {
    markPrevious(t("Updating…", "正在更新…"));
  } else {
    clearResult();
    $("status").hidden = true;
    $("canvas").replaceChildren(box);
  }
  const task = { controller: new AbortController(), worker: null };
  job = task;
  try {
    clearTimeout(expiry);
    clearTimeout(scheduled);
    timer = setTimeout(
      () =>
        fail(
          t(
            "Time limit reached. Try a smaller file.",
            "运行超时，请尝试较小的文件。",
          ),
        ),
      spec.timeout * 1000,
    );
    if (needsRuntime) {
      await fetchRuntime(task.controller.signal);
      if (job !== task) return;
      progress.textContent = t(
        "Starting the app locally…",
        "正在本地启动应用…",
      );
    }
    if (spec.media?.extension && request.media.link) {
      progress.textContent = t(
        "Checking site permission…",
        "正在确认站点授权…",
      );
      const granted = await authorizeSite();
      if (job !== task) return;
      if (!granted) {
        dirty();
        notify(mediaMessage("permission"));
        return;
      }
    }
    // Media workers inspect the input before requesting the (much larger) Python runtime.
    const worker = (task.worker = standby || prepareWorker(!!spec.media));
    standby = null;
    worker.onmessage = ({ data }) => {
      if (task !== job || data.prepared) return;
      if (
        data.renderDocument &&
        spec.engine?.abi === "dom" &&
        typeof renderDocument === "function"
      ) {
        try {
          renderDocument(worker, data.renderDocument, data.port);
        } catch (error) {
          fail(error.message);
        }
        return;
      }
      if (data.phase) {
        if (data.phase === "runtime" && spec.media) {
          try {
            sendRuntime(worker, false);
          } catch (e) {
            fail(e.message);
            return;
          }
        }
        progress.textContent = spec.media
          ? mediaProgress(data)
          : t("Running…", "运行中…");
        $("run").lastChild.textContent = spec.media
          ? progress.textContent.split(" · ")[0]
          : progress.textContent;
        return;
      }
      if (data.error) {
        fail(data.error, data.logs);
        return;
      }
      stop();
      clearResult();
      showOutput({ ...data, auto });
      scheduleWarm();
    };
    worker.onerror = (e) => {
      if (task === job)
        fail(
          e.message ||
            t(
              "Open the saved HTML in a recent version of Chrome or Edge.",
              "请在新版 Chrome 或 Edge 中打开文件。",
            ),
        );
    };
    worker.postMessage({
      ...request,
      sources: bundle.sources,
      helpers: spec.helpers,
      toolAssets: bundle.toolAssets,
      helperSource:
        spec.helpers && new Blob([bundle.worker], { type: "text/javascript" }),
    });
  } catch (e) {
    if (task === job) fail(e.message);
  }
}

function expand() {
  const full = $("preview").classList.toggle("full");
  tooltip(
    $("expand"),
    full ? "shrink" : "expand",
    full ? t("Restore size", "恢复大小") : t("Expand preview", "放大预览"),
  );
  for (const selector of [".top", ".heading", "#tasks", "#form", "footer"])
    document.querySelector(selector).inert = full;
  $("expand").focus({ preventScroll: true });
}
document.documentElement.lang = spec.language;
document.title = $("title").textContent = spec.title;
$("subtitle").textContent = spec.description;
if (spec.engine?.jsCodegen || spec.notebookKernel) {
  const note = document.createElement("p");
  note.className = "muted";
  note.id = "code-warning";
  note.textContent = spec.notebookKernel ? t("This tool runs Python code in notebooks. Only open notebooks you trust.", "此工具会运行笔记本中的 Python 代码。请只打开可信的笔记本。") : t(
    "This tool can run JavaScript from your input. Only use files and templates you trust.",
    "此工具可以执行输入中的 JavaScript。请只使用可信的文件和模板。",
  );
  $("message").before(note);
}
setupHeader();
$("attribution").textContent = spec.engine
  ? spec.engine.label || spec.name + " " + spec.engine.version
  : spec.packages.length && !spec.sources.length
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
$("reset").onclick = () => {
  reset();
  warm();
};
$("save").onclick = () => {
  const file = current.file.name;
  $("live").textContent = t("Downloading ", "正在下载 ") + file;
  $("save").firstElementChild.replaceChildren(icon("check", 16));
  setTimeout(
    () => $("save").firstElementChild.replaceChildren(icon("download", 16)),
    1500,
  );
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
    notify(
      t("Select the text and copy it manually.", "请选中文本后手动复制。"),
    );
  }
};
$("form").addEventListener(
  "invalid",
  (e) => {
    if ($("advanced").contains(e.target)) {
      $("find-options").value = "";
      filterOptions();
      $("advanced").open = true;
      const section = e.target.closest(".option-section");
      if (section) section.open = true;
    }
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
async function start() {
  // Only inflate samples from the chosen app. Leave small, uncompressed apps synchronous.
  const packed = Object.entries(bundle.samples || {}).filter(
    ([, item]) => item?.codec === "gzip",
  );
  let failed = false;
  if (packed.length) {
    $("form").inert = true;
    busy(true);
    $("cancel").hidden = true;
    for (const [name, item] of packed) {
      try {
        const stream = new Blob([decode(item.data)])
          .stream()
          .pipeThrough(new DecompressionStream("gzip"));
        bundle.samples[name] = new Uint8Array(
          await new Response(stream).arrayBuffer(),
        );
      } catch {
        delete bundle.samples[name];
        failed = true;
      }
    }
    $("form").inert = false;
    busy(false);
  }
  setupTasks();
  reset();
  if (failed)
    notify(
      t(
        "Could not open a sample. Choose your own file.",
        "示例解压失败，请选择本机文件。",
      ),
    );
  else if (spec.autorun) run(true);
  else scheduleWarm(spec.media ? 550 : 100);
}
start();
$("form").addEventListener("input", warm);
$("form").addEventListener("change", warm);
$("form").addEventListener("drop", warm);
