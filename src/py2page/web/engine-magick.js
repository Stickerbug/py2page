// Apply the supported command in order via the pinned ImageMagick Q8 API.
// The image, settings and output buffer are local to this run.
function geometry(api, shape) {
  if (
    !/^(?:\d{1,4}(?:x\d{0,4})?|x\d{1,4}|\d{1,3}%)[!><^]?$/.test(shape) ||
    shape.match(/\d+/g).some((n) => Number(n) > 8192 || Number(n) === 0)
  )
    throw Error("Use a width or dimensions up to 8192 × 8192");
  return new api.MagickGeometry(shape);
}
async function execute({ glue: api, wasm }, argv, stdin, entry, [input]) {
  const tag = String.fromCharCode(...input.bytes.subarray(0, 12));
  const format = tag.startsWith("\x89PNG\r\n\x1a\n")
    ? "PNG"
    : tag.startsWith("\xff\xd8\xff")
      ? "JPEG"
      : tag.startsWith("RIFF") && tag.endsWith("WEBP")
        ? "WEBP"
        : null;
  if (!format) throw Error("Expected PNG, JPEG or WebP data");
  const name = argv.at(-1);
  const target = { jpg: "JPEG", jpeg: "JPEG", png: "PNG", webp: "WEBP" }[
    name.split(".").pop().toLowerCase()
  ];
  if (!target || argv[1] !== input.path) throw Error("Expected one input and one output image");
  await api.initializeImageMagick(wasm);
  const limits = api.ResourceLimits;
  limits.memory = 192n * 1024n * 1024n;
  limits.disk = 0n;
  limits.height = limits.width = 16384n;
  limits.maxProfileSize = 8n * 1024n * 1024n;
  const settings = new api.MagickReadSettings({ format, frameIndex: 0, frameCount: 1 });
  const output = api.ImageMagick.read(input.bytes, settings, (img) => {
    let gravity = api.Gravity.Undefined;
    for (let i = 2; i < argv.length - 1; i++) {
      switch (argv[i]) {
        case "-gravity": {
          const position = argv[++i].toLowerCase();
          gravity = api.Gravity[position[0].toUpperCase() + position.slice(1)];
          break;
        }
        case "-background":
          img.backgroundColor = new api.MagickColor(argv[++i]);
          break;
        case "-extent":
          img.extent(geometry(api, argv[++i]), gravity, img.backgroundColor);
          break;
        case "-negate":
          img.negate();
          break;
        case "-blur":
          img.blur(0, Number(argv[++i].slice(2)));
          break;
        case "-sharpen":
          img.sharpen(0, Number(argv[++i].slice(2)));
          break;
        case "-resize":
          img.resize(geometry(api, argv[++i]));
          break;
        case "-thumbnail":
          img.thumbnail(geometry(api, argv[++i]));
          break;
        case "-colorspace":
          img.colorSpace = api.ColorSpace[argv[++i]];
          break;
        case "-quality":
          img.quality = Number(argv[++i]);
          break;
        case "-rotate":
          img.rotate(Number(argv[++i]));
          break;
        case "-auto-orient":
          img.autoOrient();
          break;
        case "-strip":
          img.strip();
          break;
        case "-flip":
          img.flip();
          break;
        case "-flop":
          img.flop();
          break;
        default:
          throw Error("Unsupported ImageMagick operation");
      }
    }
    // The native view becomes invalid when the callback returns.
    return img.write(target, (data) => {
      if (data.length > maxOutput) throw Error("Image exceeds 16 MiB");
      return data.slice();
    });
  });
  return { name, output };
}
