import { deflateSync, inflateSync } from "node:zlib";

export interface LifecycleState {
  readonly platform: NodeJS.Platform;
  readonly quitting: boolean;
  readonly hasTray: boolean;
}

export interface TrayIconChoice {
  readonly asset: string;
  readonly template: boolean;
  readonly tintRgb: readonly [number, number, number] | null;
}

export interface WindowCloseEvent {
  preventDefault: () => void;
}

export interface HideableWindow {
  hide: () => void;
}

export interface LifecycleDeps {
  readonly platform: NodeJS.Platform;
  readonly hasTray: () => boolean;
  readonly hasService: () => boolean;
  readonly onShowWindow: () => void;
  readonly stopService: () => Promise<void>;
  readonly destroyTray: () => void;
  readonly quitApp: () => void;
}

export function shouldHideOnWindowClose(state: LifecycleState): boolean {
  if (state.quitting) return false;
  if (state.platform === "darwin") return true;
  return state.hasTray;
}

export function shouldQuitOnAllWindowsClosed(state: LifecycleState): boolean {
  return !shouldHideOnWindowClose(state);
}

export function shouldRestoreOnTrayClick(platform: NodeJS.Platform): boolean {
  return platform !== "darwin";
}

export function trayIconChoice(platform: NodeJS.Platform, darkTheme: boolean): TrayIconChoice {
  if (platform === "darwin") {
    return { asset: "trayTemplate.png", template: true, tintRgb: null };
  }
  return {
    asset: "trayTemplate@2x.png",
    template: false,
    tintRgb: darkTheme ? [245, 245, 247] : [29, 29, 31],
  };
}

export function createWindowLifecycle(deps: LifecycleDeps) {
  let quitting = false;
  let stopping: Promise<void> | null = null;

  const currentState = (): LifecycleState => ({
    platform: deps.platform,
    quitting,
    hasTray: deps.hasTray(),
  });

  const stopAndQuit = (): Promise<void> => {
    if (stopping !== null) return stopping;
    stopping = (async () => {
      await deps.stopService();
      deps.destroyTray();
      deps.quitApp();
    })();
    return stopping;
  };

  return {
    isQuitting: (): boolean => quitting,
    onWindowClose(event: WindowCloseEvent, targetWindow: HideableWindow): void {
      if (shouldHideOnWindowClose(currentState())) {
        event.preventDefault();
        targetWindow.hide();
      }
    },
    onWindowAllClosed(): void {
      if (shouldQuitOnAllWindowsClosed(currentState())) {
        deps.quitApp();
      }
    },
    onTrayClick(): void {
      if (shouldRestoreOnTrayClick(deps.platform)) {
        deps.onShowWindow();
      }
    },
    onBeforeQuit(event: WindowCloseEvent): Promise<void> | null {
      quitting = true;
      if (deps.hasService() || stopping !== null) {
        event.preventDefault();
        return stopAndQuit();
      }
      deps.destroyTray();
      return null;
    },
  };
}

const PNG_SIGNATURE = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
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

function crc32(buf: Buffer): number {
  let c = 0xffffffff;
  for (let i = 0; i < buf.length; i += 1) {
    c = CRC_TABLE[(c ^ buf[i]) & 0xff] ^ (c >>> 8);
  }
  return (c ^ 0xffffffff) >>> 0;
}

function paethPredictor(a: number, b: number, c: number): number {
  const p = a + b - c;
  const pa = Math.abs(p - a);
  const pb = Math.abs(p - b);
  const pc = Math.abs(p - c);
  if (pa <= pb && pa <= pc) return a;
  if (pb <= pc) return b;
  return c;
}

function pngChunk(kind: string, data: Buffer): Buffer {
  const buf = Buffer.alloc(12 + data.length);
  buf.writeUInt32BE(data.length, 0);
  buf.write(kind, 4, 4, "ascii");
  data.copy(buf, 8);
  buf.writeUInt32BE(crc32(buf.subarray(4, 8 + data.length)), 8 + data.length);
  return buf;
}

/** 将模板 PNG（灰度+Alpha 或 RGBA）重新着色为非透明单色 RGBA PNG，用于 Windows/Linux 托盘高对比度展示。 */
export function tintTemplatePng(pngBuffer: Buffer, rgb: readonly [number, number, number]): Buffer {
  if (!pngBuffer.subarray(0, 8).equals(PNG_SIGNATURE)) {
    throw new Error("Invalid PNG signature.");
  }
  let pos = 8;
  let width = 0;
  let height = 0;
  let bitDepth = 0;
  let colorType = 0;
  const idat: Buffer[] = [];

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
      if (bitDepth !== 8 || (colorType !== 4 && colorType !== 6)) {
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

  const bpp = colorType === 6 ? 4 : 2;
  const stride = width * bpp;
  const raw = inflateSync(Buffer.concat(idat));
  let prev = new Uint8Array(stride);
  let offset = 0;
  const outRaw = Buffer.alloc(height * (1 + width * 4));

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
      else if (filter === 4) row[x] = (value + paethPredictor(left, up, upLeft)) & 0xff;
      else throw new Error(`Unsupported PNG filter: ${filter}`);
    }
    prev = row;

    const dstRowStart = y * (1 + width * 4);
    outRaw[dstRowStart] = 0;
    for (let x = 0; x < width; x += 1) {
      const alpha = row[x * bpp + (bpp - 1)];
      const dstIdx = dstRowStart + 1 + x * 4;
      if (alpha === 0) {
        outRaw[dstIdx] = 0;
        outRaw[dstIdx + 1] = 0;
        outRaw[dstIdx + 2] = 0;
        outRaw[dstIdx + 3] = 0;
      } else {
        outRaw[dstIdx] = rgb[0];
        outRaw[dstIdx + 1] = rgb[1];
        outRaw[dstIdx + 2] = rgb[2];
        outRaw[dstIdx + 3] = alpha;
      }
    }
  }

  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(width, 0);
  ihdr.writeUInt32BE(height, 4);
  ihdr[8] = 8;
  ihdr[9] = 6;
  return Buffer.concat([
    PNG_SIGNATURE,
    pngChunk("IHDR", ihdr),
    pngChunk("IDAT", deflateSync(outRaw, { level: 9 })),
    pngChunk("IEND", Buffer.alloc(0)),
  ]);
}
