import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { deflateSync, inflateSync } from "node:zlib";

export const DEFAULT_ICON_SIZES = [16, 24, 32, 48, 64, 128, 256];

const PNG_SIG = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
const CRC_TABLE = (() => {
  const table = new Uint32Array(256);
  for (let n = 0; n < 256; n += 1) {
    let c = n;
    for (let k = 0; k < 8; k += 1) {
      c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    }
    table[n] = c >>> 0;
  }
  return table;
})();

function crc32(buf) {
  let c = 0xffffffff;
  for (let i = 0; i < buf.length; i += 1) {
    c = CRC_TABLE[(c ^ buf[i]) & 0xff] ^ (c >>> 8);
  }
  return (c ^ 0xffffffff) >>> 0;
}

function paeth(a, b, c) {
  const p = a + b - c;
  const pa = Math.abs(p - a);
  const pb = Math.abs(p - b);
  const pc = Math.abs(p - c);
  if (pa <= pb && pa <= pc) return a;
  if (pb <= pc) return b;
  return c;
}

export function decodePngRgba(pngBuffer) {
  if (!pngBuffer.subarray(0, 8).equals(PNG_SIG)) {
    throw new Error("Input file is not a valid PNG signature.");
  }
  let pos = 8;
  let width = 0;
  let height = 0;
  let bitDepth = 0;
  let colorType = 0;
  const idat = [];

  while (pos + 8 <= pngBuffer.length) {
    const length = pngBuffer.readUInt32BE(pos);
    const kind = pngBuffer.toString("ascii", pos + 4, pos + 8);
    const dataStart = pos + 8;
    const dataEnd = dataStart + length;
    if (dataEnd + 4 > pngBuffer.length) {
      throw new Error(`Truncated PNG chunk: ${kind}`);
    }
    const chunk = pngBuffer.subarray(dataStart, dataEnd);
    if (kind === "IHDR") {
      width = chunk.readUInt32BE(0);
      height = chunk.readUInt32BE(4);
      bitDepth = chunk[8];
      colorType = chunk[9];
      if (bitDepth !== 8 || (colorType !== 6 && colorType !== 2)) {
        throw new Error(`Unsupported PNG format bitDepth=${bitDepth} colorType=${colorType}`);
      }
      if (chunk[12] !== 0) {
        throw new Error("Interlaced PNG is not supported.");
      }
    } else if (kind === "IDAT") {
      idat.push(chunk);
    } else if (kind === "IEND") {
      break;
    }
    pos = dataEnd + 4;
  }

  const bpp = colorType === 6 ? 4 : 3;
  const stride = width * bpp;
  const raw = inflateSync(Buffer.concat(idat));
  const rgba = new Uint8Array(width * height * 4);
  let prev = new Uint8Array(stride);
  let offset = 0;

  for (let y = 0; y < height; y += 1) {
    const filter = raw[offset++];
    const row = new Uint8Array(stride);
    for (let x = 0; x < stride; x += 1) {
      const value = raw[offset++];
      const left = x >= bpp ? row[x - bpp] : 0;
      const up = prev[x];
      const upLeft = x >= bpp ? prev[x - bpp] : 0;
      if (filter === 0) row[x] = value;
      else if (filter === 1) row[x] = (value + left) & 0xff;
      else if (filter === 2) row[x] = (value + up) & 0xff;
      else if (filter === 3) row[x] = (value + ((left + up) >> 1)) & 0xff;
      else if (filter === 4) row[x] = (value + paeth(left, up, upLeft)) & 0xff;
      else throw new Error(`Unsupported PNG filter: ${filter}`);
    }
    prev = row;
    for (let x = 0; x < width; x += 1) {
      const srcIdx = x * bpp;
      const dstIdx = (y * width + x) * 4;
      rgba[dstIdx] = row[srcIdx];
      rgba[dstIdx + 1] = row[srcIdx + 1];
      rgba[dstIdx + 2] = row[srcIdx + 2];
      rgba[dstIdx + 3] = bpp === 4 ? row[srcIdx + 3] : 255;
    }
  }
  return { width, height, rgba };
}

export function resizeRgba(src, srcW, srcH, dstW, dstH) {
  const out = new Uint8Array(dstW * dstH * 4);
  const scaleX = srcW / dstW;
  const scaleY = srcH / dstH;
  for (let dy = 0; dy < dstH; dy += 1) {
    const y0 = Math.floor(dy * scaleY);
    const y1 = Math.max(y0 + 1, Math.min(srcH, Math.ceil((dy + 1) * scaleY)));
    for (let dx = 0; dx < dstW; dx += 1) {
      const x0 = Math.floor(dx * scaleX);
      const x1 = Math.max(x0 + 1, Math.min(srcW, Math.ceil((dx + 1) * scaleX)));
      let r = 0;
      let g = 0;
      let b = 0;
      let a = 0;
      let count = 0;
      for (let sy = y0; sy < y1; sy += 1) {
        for (let sx = x0; sx < x1; sx += 1) {
          const idx = (sy * srcW + sx) * 4;
          const alpha = src[idx + 3];
          r += src[idx] * alpha;
          g += src[idx + 1] * alpha;
          b += src[idx + 2] * alpha;
          a += alpha;
          count += 1;
        }
      }
      const dstIdx = (dy * dstW + dx) * 4;
      const outA = Math.round(a / count);
      out[dstIdx + 3] = outA;
      if (a > 0) {
        out[dstIdx] = Math.round(r / a);
        out[dstIdx + 1] = Math.round(g / a);
        out[dstIdx + 2] = Math.round(b / a);
      }
    }
  }
  return out;
}

function pngChunk(kind, data) {
  const buf = Buffer.alloc(12 + data.length);
  buf.writeUInt32BE(data.length, 0);
  buf.write(kind, 4, 4, "ascii");
  data.copy(buf, 8);
  buf.writeUInt32BE(crc32(buf.subarray(4, 8 + data.length)), 8 + data.length);
  return buf;
}

export function encodePngRgba(width, height, rgba) {
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(width, 0);
  ihdr.writeUInt32BE(height, 4);
  ihdr[8] = 8;
  ihdr[9] = 6;
  const raw = Buffer.alloc(height * (1 + width * 4));
  for (let y = 0; y < height; y += 1) {
    const rowStart = y * (1 + width * 4);
    raw[rowStart] = 0;
    Buffer.from(rgba.buffer, rgba.byteOffset + y * width * 4, width * 4).copy(raw, rowStart + 1);
  }
  const idat = deflateSync(raw, { level: 9 });
  return Buffer.concat([
    PNG_SIG,
    pngChunk("IHDR", ihdr),
    pngChunk("IDAT", idat),
    pngChunk("IEND", Buffer.alloc(0)),
  ]);
}

export function buildIcoFromPng(pngBuffer, sizes = DEFAULT_ICON_SIZES) {
  const { width, height, rgba } = decodePngRgba(pngBuffer);
  const images = sizes.map((size) => {
    const pixels = size === width && size === height ? rgba : resizeRgba(rgba, width, height, size, size);
    return { size, payload: encodePngRgba(size, size, pixels) };
  });

  const headerSize = 6 + images.length * 16;
  let offset = headerSize;
  const header = Buffer.alloc(headerSize);
  header.writeUInt16LE(0, 0);
  header.writeUInt16LE(1, 2);
  header.writeUInt16LE(images.length, 4);

  images.forEach((entry, index) => {
    const pos = 6 + index * 16;
    const dimByte = entry.size >= 256 ? 0 : entry.size;
    header[pos] = dimByte;
    header[pos + 1] = dimByte;
    header[pos + 2] = 0;
    header[pos + 3] = 0;
    header.writeUInt16LE(1, pos + 4);
    header.writeUInt16LE(32, pos + 6);
    header.writeUInt32LE(entry.payload.length, pos + 8);
    header.writeUInt32LE(offset, pos + 12);
    offset += entry.payload.length;
  });
  return Buffer.concat([header, ...images.map((item) => item.payload)]);
}

export function parseIcoEntries(icoBuffer) {
  const reserved = icoBuffer.readUInt16LE(0);
  const type = icoBuffer.readUInt16LE(2);
  const count = icoBuffer.readUInt16LE(4);
  if (reserved !== 0 || type !== 1) {
    throw new Error("Invalid ICO header.");
  }
  const entries = [];
  for (let i = 0; i < count; i += 1) {
    const pos = 6 + i * 16;
    const w = icoBuffer[pos] === 0 ? 256 : icoBuffer[pos];
    const h = icoBuffer[pos + 1] === 0 ? 256 : icoBuffer[pos + 1];
    const size = icoBuffer.readUInt32LE(pos + 8);
    const offset = icoBuffer.readUInt32LE(pos + 12);
    const payload = icoBuffer.subarray(offset, offset + size);
    entries.push({ width: w, height: h, size, offset, isPng: payload.subarray(0, 8).equals(PNG_SIG) });
  }
  return entries;
}

const isCli =
  process.argv[1] && resolve(process.argv[1]) === resolve(fileURLToPath(import.meta.url));

if (isCli) {
  const root = resolve(dirname(fileURLToPath(import.meta.url)), "..", "build-resources");
  const srcPng = join(root, "icon.png");
  if (!existsSync(srcPng)) {
    throw new Error(`Missing source icon: ${srcPng}`);
  }
  const icoPath = join(root, "icon.ico");
  writeFileSync(icoPath, buildIcoFromPng(readFileSync(srcPng)));
  console.log(`Wrote ${icoPath}`);
}
