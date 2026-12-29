// Cap decoded dimensions before loading user-supplied PNG or JPEG images.
function rasterSize(bytes) {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  if (
    bytes.length >= 24 &&
    view.getUint32(0) === 0x89504e47 &&
    view.getUint32(4) === 0x0d0a1a0a &&
    view.getUint32(12) === 0x49484452
  )
    return [view.getUint32(16), view.getUint32(20)];
  if (bytes.length >= 4 && view.getUint16(0) === 0xffd8) {
    // Read SOF without decoding, including progressive JPEGs.
    let p = 2;
    while (p + 9 < bytes.length && bytes[p] === 0xff) {
      while (bytes[p] === 0xff) p++;
      if (p + 8 > bytes.length) break;
      const code = bytes[p++];
      const length = view.getUint16(p);
      if (length < 2 || p + length > bytes.length || code === 0xda || code === 0xd9) break;
      if ([0xc0, 0xc1, 0xc2].includes(code) && length >= 8)
        return [view.getUint16(p + 5), view.getUint16(p + 3)];
      p += length;
    }
  }
  throw Error("Choose a PNG or JPEG image.");
}

function checkRaster(bytes) {
  const [width, height] = rasterSize(bytes);
  if (!width || !height || width * height > 16000000 || width > 16384 || height > 16384)
    throw Error("Use a nonempty image of up to 16 megapixels and 16384 pixels per side.");
  return bytes[0] === 0x89 ? "image/png" : "image/jpeg";
}
