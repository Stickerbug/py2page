// Only the generated extension loads this module. No messages from tabs,
// content scripts or arbitrary pages can request a grant or start a transfer.
const siteGrant = { origins: [mediaOrigin + "/*"] };
const permissionApi = globalThis.chrome?.permissions;
let hostAllowed = false;
let accessEpoch = 0;

function hostBadge(box) {
  const row = el("div", "host-access");
  row.append(icon("shield", 18), el("bdi", "", mediaHost));
  const status = el("span");
  status.id = "host-state";
  status.setAttribute("role", "status");
  const revoke = button(t("Revoke", "撤销授权"), revokeSite, "quiet");
  revoke.id = "revoke-site";
  row.append(status, revoke);
  box.prepend(row);
  box.append(
    el(
      "small",
      null,
      t(
        "Public media only. The browser remembers access until you revoke it.",
        "仅读取公开媒体。授权后浏览器会记住此站点，可随时撤销。",
      ),
    ),
  );
}

function refreshBadge() {
  const state = $("host-state");
  if (!state) return;
  state.textContent = hostAllowed ? t("Allowed", "已授权") : t("Permission needed", "待授权");
  state.parentElement.classList.toggle("allowed", hostAllowed);
  $("revoke-site").hidden = !hostAllowed;
  labels.run = hostAllowed ? tasks[activeTask].action : t("Allow & process", "授权并处理");
  if (!job) $("run").replaceChildren(labels.run, icon("right", 19));
}

function setAccess(granted) {
  const changed = granted !== hostAllowed;
  hostAllowed = granted;
  if (!changed || mediaMode !== "link") return;
  refreshBadge();
  // A removal in another tab cancels this tab's network job too.
  if (!granted && job) dirty();
  else if (!job && !currentResult) mediaPreview();
}

async function readAccess() {
  const epoch = ++accessEpoch;
  let granted = false;
  try {
    granted = (await permissionApi?.contains(siteGrant)) === true;
  } catch {
    // A disabled extension or an invalidated context cannot start a read.
  }
  if (epoch === accessEpoch) setAccess(granted);
  return granted && hostAllowed;
}

async function authorizeSite() {
  if (!permissionApi || self !== top) return false;
  if (!hostAllowed) {
    // Call synchronously from form submission to preserve user activation.
    try {
      if (!(await permissionApi.request(siteGrant))) return false;
    } catch {
      return false;
    }
  }
  return readAccess();
}

async function revokeSite() {
  try {
    await permissionApi.remove(siteGrant);
  } catch {
    // Re-read even if the browser refused the request.
  }
  if (await readAccess())
    notify(
      t(
        "Remove site access in the browser’s extension settings.",
        "请到浏览器的扩展设置中撤销授权。",
      ),
    );
  else $("mediaURL")?.focus();
}
permissionApi?.onRemoved.addListener(() => {
  ++accessEpoch;
  setAccess(false);
});
permissionApi?.onAdded.addListener(readAccess);
window.addEventListener("focus", readAccess);
readAccess();
