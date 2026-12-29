// Only served on loopback. The bearer is never put in a query or sent to yt-dlp.
const token = location.hash.slice(1);
async function api(path, body = {}) {
  const reply = await fetch("/" + path, {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: "Bearer " + token },
    body: JSON.stringify(body),
    cache: "no-store",
    credentials: "omit",
    redirect: "error",
  });
  if (reply.status === 403)
    throw Error(
      t("Reopen the private link from the launcher.", "请重新打开启动器提供的专用链接。"),
    );
  const info = await reply.json();
  if (!reply.ok) throw Error(info.error || "Request failed");
  return info;
}
let poll;
function show(info) {
  clearTimeout(poll);
  busy = info.state === "running";
  $("start").hidden = busy;
  $("cancel").hidden = !busy;
  $("start").disabled = busy || sessionEnded || !!blocked();
  $("editable").disabled = $("reset").disabled = busy;
  for (const btn of document.querySelectorAll("#tabs button, .choice button")) btn.disabled = busy;
  if (info.state === "idle") return;
  $("outcome").hidden = false;
  $("outcome").dataset.state = info.state;
  const states = {
    running: t("Running…", "正在运行…"),
    cancelled: t("Cancelled", "已取消"),
    failed: t("Could not finish", "运行失败"),
    timeout: t("Time limit reached", "已超时"),
    done: info.files?.length
      ? t("Saved", "已保存")
      : t("Finished without a file", "已完成，未生成文件"),
  };
  $("state").textContent = states[info.state];
  $("saved").textContent = info.files?.length ? info.files.join(" · ") + "\n" + info.directory : "";
  $("logs").textContent = info.log;
  if (!busy && (!info.files?.length || info.state === "failed")) $("details").open = true;
  if (busy) {
    $("logs").scrollTop = $("logs").scrollHeight;
    poll = setTimeout(() => request("status"), 450);
  }
}
let sequence = 0;
async function request(path, body) {
  const id = ++sequence;
  clearTimeout(poll);
  try {
    const info = await api(path, body);
    if (id !== sequence) return;
    if (path === "quit") {
      sessionEnded = true;
      $("quit").disabled = true;
      show({ state: "idle" });
      $("outcome").hidden = true;
      $("hint").textContent = t(
        "Local session closed. You can close this tab.",
        "本机服务已关闭，可以关闭此标签页。",
      );
      return;
    }
    show(info);
  } catch (err) {
    if (id !== sequence) return;
    show({ state: "idle" });
    alertText(err.message);
  }
}
$("copy").className = "secondary";
$("start").hidden = $("quit").hidden = false;
$("logs-title").textContent = t("Output & logs", "结果与日志");
$("quit").textContent = t("Exit", "退出");
$("editor").onsubmit = (e) => {
  e.preventDefault();
  if (busy || sessionEnded || blocked()) return;
  const error = validateCommand();
  if (error) {
    alertText(error);
    return;
  }
  const body = { url: $("inputs").querySelector("input").value.trim(), options: {} };
  for (const p of enabledParts()) body.options[p.flag] = p.values[0] ?? true;
  alertText();
  $("details").open = true;
  show({ state: "running", log: "" });
  request("run", body);
};
$("cancel").onclick = () => request("cancel");
$("quit").onclick = () => request("quit");
request("status");
