// One short-lived Tesseract instance per recognition. No URL or filesystem
// operand reaches the engine. Its private filesystem contains a single image
// and unpacked copies of the requested static models.
function ocrOptions(tokens) {
  const formats = new Set();
  const options = new Map();
  const variables = {
    tessedit_create_txt: "txt",
    tessedit_create_tsv: "tsv",
    tessedit_create_boxfile: "box",
    tessedit_create_hocr: "hocr",
    tessedit_create_pdf: "pdf",
  };
  let lang = "eng",
    mode = "3",
    dpi = null;
  for (let i = 0; i < tokens.length; i++) {
    const flag = tokens[i];
    if (["txt", "tsv", "hocr", "box", "makebox", "pdf"].includes(flag))
      formats.add(flag === "makebox" ? "box" : flag);
    else if (flag === "batch.nochop" && tokens[i + 1] === "makebox") continue;
    else if (flag === "-l") lang = tokens[++i];
    else if (flag === "--psm") mode = tokens[++i];
    else if (flag === "--oem") {
      if (!["1", "3"].includes(tokens[++i])) throw Error("Use OCR engine mode 1 (LSTM) or 3.");
    } else if (flag === "--dpi") {
      dpi = Number(tokens[++i]);
      if (!Number.isInteger(dpi) || dpi < 70 || dpi > 2400) throw Error("Use 70 to 2400 DPI.");
    } else if (flag === "-c" || /^tessedit_create_[a-z_]+=1$/.test(flag)) {
      // Some frontends group several renderer switches after a single -c.
      const match = /^([a-z_]+)=(.{0,2048})$/.exec(flag === "-c" ? tokens[++i] : flag);
      if (!match) throw Error("Use -c option=value.");
      const [, key, value] = match;
      if (Object.hasOwn(variables, key) && value === "1") formats.add(variables[key]);
      else if (
        [
          "tessedit_char_whitelist",
          "tessedit_char_blacklist",
          "preserve_interword_spaces",
          "user_defined_dpi",
        ].includes(key)
      )
        options.set(key, value);
      else throw Error("Unsupported Tesseract variable: " + key);
    } else throw Error("Unsupported Tesseract option: " + flag);
  }
  if (!formats.size) formats.add("txt");
  if (!/^(?:[3-9]|10|11|13)$/.test(mode)) throw Error("Choose page segmentation 3–11 or 13.");
  if (!lang || lang.length > 64 || lang.split("+").length > 4)
    throw Error("Choose up to four languages.");
  return { lang, mode, dpi, formats, options };
}

function searchablePdf(core, api) {
  // The upstream build embeds its own glyphless font at /pdf.ttf.
  const renderer = new core.TessPDFRenderer("output", "/", false);
  try {
    if (
      !renderer.happy() ||
      !renderer.BeginDocument("OCR") ||
      !renderer.AddImage(api) ||
      !renderer.EndDocument()
    )
      throw Error("Could not generate a searchable PDF.");
    return core.FS.readFile("/output.pdf");
  } finally {
    core.destroy(renderer);
  }
}

async function recognizeImage({ glue, wasm, assets }, bytes, tokens) {
  checkRaster(bytes);
  const { lang, mode, dpi, formats, options } = ocrOptions(tokens);
  const codes = [...new Set(lang.split("+"))];
  for (const code of codes) {
    if (!/^[a-z_]+$/.test(code) || !Object.hasOwn(assets, "lang_" + code))
      throw Error("Missing language " + code + ". Rebuild with --ocr-language " + code + ".");
  }
  let logs = "";
  const core = await glue.default({
    printErr(line) {
      if (logs.length < 32000) logs += String(line).slice(0, 2048) + "\n";
    },
    instantiateWasm(imports, callback) {
      const instance = new WebAssembly.Instance(wasm, imports);
      callback(instance, wasm);
      return instance.exports;
    },
  });
  for (const code of codes)
    core.FS.writeFile("/" + code + ".traineddata", await inflate(assets["lang_" + code]));
  core.FS.writeFile("/input", bytes);
  const api = new core.TessBaseAPI();
  try {
    if (api.Init(null, lang, 1)) throw Error("Could not initialize the selected OCR language.");
    api.SetPageSegMode(Number(mode));
    for (const [name, value] of options) {
      if (!api.SetVariable(name, value)) throw Error("Invalid Tesseract setting: " + name);
    }
    if (api.SetImageFile(1, 0)) throw Error("Unreadable image. Try a fresh PNG or JPEG.");
    if (dpi) api.SetSourceResolution(dpi);
    if (api.Recognize(null)) throw Error("Recognition failed. Try a clearer image.");
    const files = new Map();
    let remaining = maxOutput;
    for (const fmt of formats) {
      let text;
      if (fmt === "tsv")
        text =
          "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n" +
          api.GetTSVText();
      else if (fmt === "hocr")
        text =
          '<!DOCTYPE html>\n<html><head><meta charset="utf-8"></head><body>\n' +
          api.GetHOCRText() +
          "</body></html>\n";
      else if (fmt === "box") text = api.GetBoxText();
      else if (fmt === "txt") text = api.GetUTF8Text();
      const data = fmt === "pdf" ? searchablePdf(core, api) : encodeText.encode(text);
      if ((remaining -= data.length) < 0) throw Error("OCR results exceed 16 MiB.");
      files.set(fmt, data);
    }
    return { files, logs };
  } finally {
    api.End();
    core.destroy(api);
  }
}
