function attachSource(label, input) {
  const row = el("div", "row filelabel");
  label.replaceWith(row);
  const picker = el("input");
  picker.type = "file";
  picker.name = "stdinSource";
  picker.hidden = true;
  const open = button(t("Open file", "打开文件"), () => picker.click());
  open.className = "source-open";
  open.prepend(icon("upload", 15));
  row.append(label, open, picker);
  let revision = 0;
  input.addEventListener("input", () => revision++);
  async function read(file) {
    if (!file) return;
    const id = ++revision;
    try {
      if (file.size > 1024 * 1024) throw Error();
      const text = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer());
      if (id !== revision || !input.isConnected) return;
      if (text.includes("\0")) throw Error();
      input.value = text;
      input.dispatchEvent(new Event("input", { bubbles: true }));
    } catch {
      if (id === revision && input.isConnected)
        notify(t("Choose UTF-8 text up to 1 MiB.", "请选择不超过 1 MiB 的 UTF-8 文本文件。"));
    }
  }
  picker.onchange = () => {
    read(picker.files[0]);
    picker.value = "";
  };
  input.ondragover = (e) => e.preventDefault();
  input.ondrop = (e) => {
    e.preventDefault();
    read(e.dataTransfer.files[0]);
  };
}
