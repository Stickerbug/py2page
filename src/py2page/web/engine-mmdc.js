// Keep decoding, argument handling, the output limit and cancellation on
// the normal worker path. The renderer alone needs a document for SVG layout.
async function loadRenderer(assets, cache) {
  const fresh = !(assets.module instanceof Blob);
  const module = fresh
    ? new Blob([await inflate(assets.module)], { type: "text/javascript" })
    : assets.module;
  self.postMessage(
    cache && fresh
      ? { prepared: true, expanded: { module } }
      : { prepared: true },
  );
  return { module };
}

async function execute({ module }, argv, input) {
  let theme = "default",
    width = 800;
  for (let i = 1; i < argv.length; i++) {
    const [flag, joined] = argv[i].split("=", 2);
    const value = joined ?? argv[++i];
    if (flag === "-t" || flag === "--theme") theme = value;
    else if (flag === "-w" || flag === "--width") width = Number(value);
    else throw Error("Unsupported diagram option " + flag);
  }
  if (
    !["default", "neutral", "dark", "forest"].includes(theme) ||
    !Number.isInteger(width) ||
    width < 160 ||
    width > 4096
  )
    throw Error("Invalid diagram options");
  if (input.length > 24000 || input.split("\n").length > 600)
    throw Error("Use one diagram up to 24,000 characters and 600 lines.");
  if (
    /^\s*---|%%\s*\{|<\s*(?:script|iframe|object|img|image|link|style)\b|^\s*click\s/im.test(
      input,
    )
  )
    throw Error(
      "Use a static diagram without configuration directives, HTML or click handlers.",
    );
  const { port1, port2 } = new MessageChannel();
  const reply = new Promise((resolve, reject) => {
    port1.onmessage = ({ data }) => {
      port1.close();
      if (data.error) reject(Error(data.error));
      else if (typeof data.svg === "string") resolve({ text: data.svg });
      else reject(Error("Missing diagram"));
    };
  });
  self.postMessage(
    { renderDocument: { input, module, theme, width }, port: port2 },
    [port2],
  );
  return reply;
}
