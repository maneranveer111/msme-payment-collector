/**
 * Pure-Node PNG icon generator for PWA manifest (192x192, 512x512, maskable 512x512).
 * Renders a crisp "₹" monogram on a #1d4ed8 (blue-700) background with zero external dependencies.
 */
import fs from "node:fs";
import path from "node:path";
import zlib from "node:zlib";

function crc32(buf) {
  let c = 0xffffffff;
  for (let i = 0; i < buf.length; i += 1) {
    c ^= buf[i];
    for (let k = 0; k < 8; k += 1) {
      c = (c >>> 1) ^ (c & 1 ? 0xedb88320 : 0);
    }
  }
  return (c ^ 0xffffffff) >>> 0;
}

function pngChunk(type, data) {
  const len = Buffer.alloc(4);
  len.writeUInt32BE(data.length, 0);
  const typeBuf = Buffer.from(type, "ascii");
  const crcBuf = Buffer.alloc(4);
  crcBuf.writeUInt32BE(crc32(Buffer.concat([typeBuf, data])), 0);
  return Buffer.concat([len, typeBuf, data, crcBuf]);
}

// 9x12 bitmap for "₹"
const RUPEE_GLYPH = [
  "111111111",
  "111111111",
  "000110000",
  "111111111",
  "111111111",
  "000110000",
  "011100000",
  "001100000",
  "000110000",
  "000011000",
  "000001100",
  "000000111",
];

function createPng(size, maskable = false) {
  const bg = [29, 78, 216, 255]; // #1d4ed8
  const fg = [255, 255, 255, 255];
  const raw = Buffer.alloc((size * 4 + 1) * size);

  const scale = Math.max(1, Math.floor((size * (maskable ? 0.42 : 0.56)) / 12));
  const glyphW = 9 * scale;
  const glyphH = 12 * scale;
  const startX = Math.floor((size - glyphW) / 2);
  const startY = Math.floor((size - glyphH) / 2);

  for (let y = 0; y < size; y += 1) {
    const rowOff = y * (size * 4 + 1);
    raw[rowOff] = 0; // filter none
    for (let x = 0; x < size; x += 1) {
      let color = bg;
      const gx = Math.floor((x - startX) / scale);
      const gy = Math.floor((y - startY) / scale);
      if (
        gx >= 0 &&
        gx < 9 &&
        gy >= 0 &&
        gy < 12 &&
        RUPEE_GLYPH[gy][gx] === "1"
      ) {
        color = fg;
      }
      const px = rowOff + 1 + x * 4;
      raw[px] = color[0];
      raw[px + 1] = color[1];
      raw[px + 2] = color[2];
      raw[px + 3] = color[3];
    }
  }

  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(size, 0);
  ihdr.writeUInt32BE(size, 4);
  ihdr[8] = 8; // bit depth
  ihdr[9] = 6; // RGBA
  ihdr[10] = 0;
  ihdr[11] = 0;
  ihdr[12] = 0;

  const sig = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]);
  const idat = zlib.deflateSync(raw);
  return Buffer.concat([
    sig,
    pngChunk("IHDR", ihdr),
    pngChunk("IDAT", idat),
    pngChunk("IEND", Buffer.alloc(0)),
  ]);
}

const outDir = path.resolve(import.meta.dirname, "../public/icons");
fs.mkdirSync(outDir, { recursive: true });
fs.writeFileSync(path.join(outDir, "icon-192.png"), createPng(192, false));
fs.writeFileSync(path.join(outDir, "icon-512.png"), createPng(512, false));
fs.writeFileSync(path.join(outDir, "icon-maskable-512.png"), createPng(512, true));
console.log("Generated PWA icons in", outDir);
