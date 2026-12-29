"use strict";
// Each preview gets a new decoder, isolated from the command and other files.
let pdfSession;
function clearPdf() {
  if (!pdfSession) return;
  const { worker, url, timeout } = pdfSession;
  pdfSession = null;
  clearTimeout(timeout);
  worker?.terminate();
  if (url) URL.revokeObjectURL(url);
}

function previewPdf(file) {
  clearPdf();
  const session = (pdfSession = {});
  const viewer = el("div", "pdf-viewer");
  const sheet = el("div", "pdf-sheet");
  const page = el("canvas");
  const bar = el("div", "pdf-bar");
  const status = el("span", "", t("Opening PDF…", "正在打开 PDF…"));
  const back = tooltip(button("", () => turn(-1)), "right", t("Previous page", "上一页"));
  const next = tooltip(button("", () => turn(1)), "right", t("Next page", "下一页"));
  const zoom = button(t("Fit width", "适合宽度"), () => {
    const wide = sheet.classList.toggle("wide");
    zoom.textContent = wide ? t("Fit page", "适合页面") : t("Fit width", "适合宽度");
    sheet.scrollTop = 0;
  });
  let index = 0;
  let busy = true;
  status.setAttribute("aria-live", "polite");
  page.setAttribute("role", "img");
  page.hidden = true;
  back.disabled = next.disabled = zoom.disabled = true;
  bar.append(back, status, next, zoom);
  sheet.append(page);
  viewer.append(sheet, bar);
  $("canvas").replaceChildren(viewer);

  function fallback(reason) {
    if (pdfSession !== session) return;
    clearPdf();
    center(
      "file",
      file.name,
      reason === "password"
        ? t("Password-protected PDF", "PDF 已加密")
        : t("PDF preview unavailable", "无法预览此 PDF"),
    );
  }
  function arm() {
    session.timeout = setTimeout(fallback, 15000);
    viewer.setAttribute("aria-busy", "true");
  }
  function turn(step) {
    if (busy || pdfSession !== session) return;
    busy = back.disabled = next.disabled = true;
    arm();
    session.worker.postMessage({ page: index + step });
  }
  try {
    session.url = URL.createObjectURL(new Blob([bundle.pdf.worker], { type: "text/javascript" }));
    const worker = (session.worker = new Worker(session.url));
    worker.onmessage = ({ data }) => {
      if (pdfSession !== session) return data.bitmap?.close();
      if (data.error) return fallback(data.error);
      clearTimeout(session.timeout);
      page.width = data.bitmap.width;
      page.height = data.bitmap.height;
      page.getContext("2d").drawImage(data.bitmap, 0, 0);
      data.bitmap.close();
      index = data.page;
      status.textContent = index + " / " + data.total;
      page.setAttribute("aria-label", file.name + " · " + status.textContent);
      busy = page.hidden = zoom.disabled = false;
      sheet.scrollTop = 0;
      back.disabled = index <= 1;
      next.disabled = index >= data.total;
      viewer.setAttribute("aria-busy", "false");
      // No extra interpreter needs to stay alive for a one-page document.
      if (data.total === 1) clearPdf();
    };
    worker.onerror = worker.onmessageerror = fallback;
    arm();
    // Never transfer the original buffer. It belongs to the file picker or download.
    const bytes = file.blob || file.bytes.slice();
    worker.postMessage(
      { bytes, modules: bundle.pdf.modules, page: 1 },
      file.blob ? [] : [bytes.buffer],
    );
  } catch {
    fallback();
  }
}
