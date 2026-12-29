function originalVideo() {
  return (
    spec.entry.target === "video" &&
    document.getElementsByName("--format")[0]?.value === "best" &&
    document.getElementsByName("sound")[0]?.value === "original"
  );
}

// Navigation belongs to the browser. Never take a destination from downloaded
// markup, an extractor, a redirect or a worker message.
function siteLink(url, id, cls, text) {
  const action = el("a", cls, text);
  action.id = id;
  action.href = url.href;
  action.target = "_blank";
  action.rel = "noopener noreferrer";
  action.referrerPolicy = "no-referrer";
  action.setAttribute("aria-label", text + " · " + url.hostname);
  action.append(icon("external", 16));
  return action;
}

// Only the host that supplied a configured sign-in path may use it. In particular,
// changing a preset to a link on a different host must drop the preset's path.
function offerSignIn(site) {
  const hosted = mediaAccess === "session";
  if (self.top !== self || (hosted && (!siteReady || $("use-session")?.checked))) return;
  const home = new URL("/", hosted ? mediaOrigin : site.origin);
  const preset = spec.media.downloadURL;
  const configured = hosted || (preset && new URL(preset).origin === home.origin);
  if (configured && spec.media.signInPath) home.pathname = spec.media.signInPath;
  const label =
    home.pathname === "/"
      ? t("Need to sign in? Open site", "需要登录？打开网站")
      : t("Sign in on the website", "前往网站登录");
  const action = siteLink(home, "site-sign-in", "quiet", label);
  const box = $("canvas").firstChild;
  action.onclick = () => {
    // A tab opening says nothing about whether sign-in succeeded. Do not
    // inspect it, poll for a session, check consent or retry automatically.
    const hint = hosted
      ? t(
          "Finish signing in on the site, then come back and select “Use my sign-in for this run”.",
          spec.media.origin
            ? "请在媒体网站完成登录，回来后勾选「本次使用登录状态」。"
            : "请在网站完成登录或验证，回来后勾选「本次使用本站登录状态」。",
        )
      : t(
          "Finish signing in on the site, then try “Download via site”. If needed, use the site’s own download button.",
          "请在网站完成登录或验证，回来后点「通过网站下载」。如仍需登录，请使用站内下载按钮。",
        );
    box.querySelector(".muted").textContent = hint;
    $("live").textContent = hint;
  };
  box.append(action);
}

function offerSiteDownload(recovery) {
  if (mediaAccess !== "public" || !originalVideo() || self.top !== self) return false;
  let url;
  try {
    url = mediaSource(mediaURL.trim());
    if (watchURL(url)) return false;
  } catch {
    return false;
  }
  center(
    "external",
    recovery ? t("Try the original link", "试试原始链接") : url.hostname,
    t(
      "Your browser may use your sign-in. The site can send an attachment or open a page.",
      "浏览器可能使用你在该站的登录状态。网站会返回下载附件或打开网页。",
    ),
  );
  $("previewTitle").textContent = t("Original file", "原文件下载");
  const box = $("canvas").firstChild;
  box.classList.add("site-download");
  if (spec.media.downloadURL === mediaURL && !recovery && !sourcePanel.querySelector(".bindings"))
    box.classList.add("preset");
  if (recovery) box.append(el("bdi", "destination", url.hostname));
  const action = siteLink(
    url,
    "download-via-site",
    "primary",
    t("Download via site", "通过网站下载"),
  );
  action.onclick = () => {
    $("live").textContent = t(
      "Opening the website. Check your browser’s downloads or the new tab.",
      "正在打开网站，请查看浏览器下载列表或新标签页。",
    );
  };
  box.append(action);
  offerSignIn(url);
  return true;
}

// A direct link can be saved with backpressure and no intermediate Blob.
// Only a click can grant write access. A normal in-page preview is always available.
function offerDiskSave(u) {
  if (typeof window.showSaveFilePicker !== "function" || !originalVideo()) return;
  const extension = u.pathname.match(/\.(mp4|webm)$/i)?.[1].toLowerCase();
  if (!extension) return;
  const title = extension.toUpperCase() + t(" video link", " 视频直链");
  if (!$("download-via-site"))
    center(
      "video",
      title,
      t(
        "Prepare a preview, or choose a file and save the original directly. Up to 2 GiB with direct save.",
        "生成视频可预览结果。直接保存可边下载边写入磁盘，最多 2 GiB。",
      ),
    );
  const save = button(
    t("Save directly to disk", "直接保存到磁盘"),
    () => saveDirectly(u, extension),
    $("download-via-site") ? "quiet" : "secondary",
  );
  save.id = "save-direct";
  save.prepend(icon("download"));
  $("canvas").firstChild.append(save);
}

// Reject mislabeled HTML, mismatched containers and empty bodies before committing.
// Only inspect the container signature. Full track validation belongs to preview mode.
function checkContainer(ext) {
  const head = new Uint8Array(12);
  let count = 0;
  return new TransformStream({
    transform(chunk, controller) {
      if (count < head.length) {
        const n = Math.min(chunk.length, head.length - count);
        head.set(chunk.subarray(0, n), count);
        count += n;
        if (count === head.length) {
          const valid =
            ext === "mp4"
              ? String.fromCharCode(...head.subarray(4, 8)) === "ftyp"
              : new DataView(head.buffer).getUint32(0) === 0x1a45dfa3;
          if (!valid) mediaError("container");
        }
      }
      controller.enqueue(chunk);
    },
    flush() {
      if (count !== head.length) mediaError("container");
    },
  });
}

async function saveDirectly(u, extension) {
  if (job) return;
  let stem;
  try {
    stem = mediaOutputStem() || "media";
  } catch (error) {
    notify(error.message);
    return;
  }
  if ($("preview").classList.contains("full")) expand();
  const session = takeMediaSession();
  const task = { controller: new AbortController() };
  const signal = task.controller.signal;
  job = task;
  notify();
  busy(true);
  const mime = "video/" + extension;
  const kind = extension.toUpperCase();
  const limit = 2 * 1024 ** 3;
  let destination;
  try {
    const handle = await window.showSaveFilePicker({
      suggestedName: stem + "." + extension,
      types: [{ description: kind, accept: { [mime]: ["." + extension] } }],
      excludeAcceptAllOption: true,
    });
    if (task !== job) return;
    if (!handle.name.toLowerCase().endsWith("." + extension)) mediaError("name");
    discardStandby();
    clearResult();
    $("status").hidden = true;
    const title = t("Saving to disk", "正在保存到磁盘");
    center("download", title, handle.name);
    const meter = el("progress", "media-meter");
    meter.setAttribute("aria-label", title);
    const status = el("span", "muted");
    $("canvas").firstChild.append(meter, status);
    const update = (data) => {
      if (job !== task) return;
      if (data.size) meter.max = data.size;
      if (data.size && data.bytes) meter.value = data.bytes;
      status.textContent = mediaProgress(data);
    };
    timer = setTimeout(() => fail(t("Save timed out.", "保存超时。")), spec.timeout * 1000);
    if (spec.media.extension && !(await readAccess())) mediaError("permission");
    signal.throwIfAborted();
    const open = mediaReader(update, { signal, limit, session });
    const { type, stream } = await open(u.href);
    if (type !== mime) {
      await stream.cancel().catch(() => {});
      mediaError("container");
    }
    signal.throwIfAborted();
    destination = await handle.createWritable();
    signal.throwIfAborted();
    await stream
      .pipeThrough(checkContainer(extension))
      .pipeTo(destination, { signal, preventClose: true });
    signal.throwIfAborted();
    await destination.close();
    destination = null;
    if (job !== task) return;
    stop();
    const done = t("Saved to disk", "已保存到磁盘");
    center("success", done, handle.name);
    $("live").textContent = done;
  } catch (error) {
    if (destination) await destination.abort().catch(() => {});
    if (job !== task) return;
    if (error.name === "AbortError") {
      dirty();
      return;
    }
    stop();
    const key = error.message?.match(/^media:(.+)$/)?.[1];
    const message =
      key === "limit"
        ? t("Direct saves are limited to 2 GiB.", "直接保存上限为 2 GiB。")
        : key
          ? mediaMessage(key)
          : t(
              "Could not save this file. Check disk access and free space, or try a preview.",
              "无法保存文件。请确认磁盘空间和写入权限，或选择生成预览。",
            );
    mediaPreview();
    notify(message);
  }
}
