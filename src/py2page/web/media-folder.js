// The main page holds the directory capability only for this tab. A run never
// writes to disk. Saving any individual result takes another user gesture.
let mediaFolder = null,
  folderWrite;
const folderRow = el("div", "folder-row");
const folderNote = el("small", "muted");
folderNote.id = "folder-note";
folderNote.setAttribute("role", "status");
const folderSave = button("", saveToMediaFolder, "quiet");
folderSave.id = "save-folder";
folderSave.setAttribute("aria-describedby", folderNote.id);
const folderForget = button(
  t("Disconnect", "断开"),
  () => {
    releaseMediaFolder();
    showMediaFolder();
    folderSave.focus();
  },
  "quiet",
);
folderForget.id = "forget-folder";
folderRow.hidden = true;
folderRow.append(folderSave, folderNote, folderForget);
$("status").after(folderRow);

function releaseMediaFolder() {
  mediaFolder = null;
  hideMediaFolder();
}
function hideMediaFolder() {
  folderWrite?.abort();
  folderWrite = null;
  folderRow.hidden = true;
  folderNote.textContent = "";
}
window.addEventListener("pagehide", releaseMediaFolder);
window.addEventListener("pageshow", (event) => {
  if (event.persisted && current?.output) showMediaFolder();
});

function showMediaFolder(message = "") {
  const task = tasks[activeTask];
  const available =
    self.isSecureContext && self === top && typeof self.showDirectoryPicker === "function";
  folderRow.hidden = !(available || task.folder || task.noOverwrites);
  folderSave.hidden = !available;
  folderSave.disabled = folderForget.disabled = !!folderWrite;
  folderForget.hidden = !mediaFolder;
  const destination = [mediaFolder?.name, ...(task.folder || [])].filter(Boolean).join("/");
  const action = mediaFolder ? t("Save here", "保存到此处") : t("Save to folder", "保存到文件夹");
  folderSave.replaceChildren(icon("folder", 16), action);
  folderNote.textContent = available
    ? message ||
      destination +
        (task.noOverwrites ? (destination ? " · " : "") + t("Skip existing files", "同名跳过") : "")
    : t(
        "This browser can only download individual files.",
        "当前浏览器不支持目录授权，请使用下载按钮。",
      );
  folderNote.title = destination;
}

// Do not truncate an existing file. Pick a numbered copy by default, or
// stop on the first collision for --no-overwrites. Look up individual names,
// never enumerate the user's directory.
async function freshMediaFile(dir, name, skip, signal) {
  const dot = name.lastIndexOf(".");
  for (let n = 0; n < 100; n++) {
    signal.throwIfAborted();
    const candidate = n ? name.slice(0, dot) + " (" + n + ")" + name.slice(dot) : name;
    try {
      await dir.getFileHandle(candidate);
    } catch (e) {
      if (e.name !== "NotFoundError") throw e;
      signal.throwIfAborted();
      return dir.getFileHandle(candidate, { create: true });
    }
    if (skip) return null;
  }
  throw Error("Folder full");
}

async function saveToMediaFolder() {
  if (folderWrite || !current?.output) return;
  const task = tasks[activeTask];
  const file = current.file;
  const parts = task.folder || [];
  const name = $("save").download;
  const operation = new AbortController();
  const { signal } = operation;
  folderWrite = operation;
  showMediaFolder(t("Saving…", "正在保存…"));
  let message, writer;
  try {
    const mode = "readwrite";
    const root = mediaFolder || (await self.showDirectoryPicker({ mode }));
    signal.throwIfAborted();
    if (root.requestPermission && (await root.requestPermission({ mode })) !== "granted")
      throw new DOMException("Access denied", "NotAllowedError");
    signal.throwIfAborted();
    mediaFolder = root;
    let dir = root;
    for (const part of parts) {
      if (!/^[\p{L}\p{N}_][\p{L}\p{N}_ .()-]{0,63}$/u.test(part) || /[. ]$/.test(part))
        throw Error("Invalid folder");
      signal.throwIfAborted();
      dir = await dir.getDirectoryHandle(part, { create: true });
    }
    if (!name || name.startsWith(".") || /[\\/\x00-\x1f]/.test(name))
      throw Error("Invalid filename");
    const target = await freshMediaFile(dir, name, task.noOverwrites, signal);
    if (!target) {
      message = t("Skipped existing file · ", "已跳过同名文件 · ") + name;
      return;
    }
    signal.throwIfAborted();
    writer = await target.createWritable({ mode: "exclusive" });
    if ((await target.getFile()).size) throw Error("File changed");
    signal.throwIfAborted();
    await writer.write(file.blob || file.bytes);
    signal.throwIfAborted();
    await writer.close();
    writer = null;
    message =
      t("Saved · ", "已保存 · ") + [root.name, ...parts, target.name].filter(Boolean).join("/");
  } catch (error) {
    if (writer) await writer.abort().catch(() => {});
    if (signal.aborted) return;
    if (["NotAllowedError", "SecurityError", "NotFoundError"].includes(error.name))
      mediaFolder = null;
    message =
      error.name === "AbortError"
        ? t("Save canceled", "已取消保存")
        : t(
            "Could not write here. Choose another folder or use Download.",
            "无法写入。请选择其他文件夹或直接下载。",
          );
  } finally {
    if (folderWrite === operation) {
      folderWrite = null;
      showMediaFolder(message);
    }
  }
}
