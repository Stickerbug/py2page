// RFC 1924 Base85, with '/' in place of '<'. Only included in Compact workers.
function unpackCompact({ data, pad }) {
  const alphabet =
    "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz!#$%&()*+-;/=>?@^_\x60{|}~";
  const digits = new Uint8Array(128).fill(255);
  for (let i = 0; i < alphabet.length; i++) digits[alphabet.charCodeAt(i)] = i;
  if (data.length % 5 || !Number.isInteger(pad) || pad < 0 || pad > 3)
    throw Error("Invalid compact resource");
  const bytes = new Uint8Array((data.length / 5) * 4);
  for (let i = 0, j = 0; i < data.length;) {
    let value = 0;
    for (let k = 0; k < 5; k++) {
      const digit = digits[data.charCodeAt(i++)];
      if (!(digit < 85)) throw Error("Invalid compact digit");
      value = value * 85 + digit;
    }
    if (value > 0xffffffff) throw Error("Invalid compact block");
    bytes[j++] = value >>> 24;
    bytes[j++] = value >>> 16;
    bytes[j++] = value >>> 8;
    bytes[j++] = value;
  }
  return self.fzstd.decompress(bytes.subarray(0, bytes.length - pad));
}
